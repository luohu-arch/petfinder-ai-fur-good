"""Item 847 W-PF58-IMPACT: GroupCV split-conformal interval and urgency-tier calibrator for shelter triage.

Pure Python 3.9+ standard library. Offline, deterministic, synthetic data only (no PetFinder rows are read).

A seeded synthetic multi-shelter cohort simulates rescuer/shelter group shift (per-shelter intercept offsets and
heteroscedastic noise) on tabular + description-length + photo-quality features. Target: days until adoption.

Protocol (GroupCV, shelter-disjoint):
  * shelters are split into K folds; for each test fold, the remaining shelters are split again into proper-train
    shelters and calibration shelters (train / calibration / test shelter sets are pairwise disjoint);
  * a ridge baseline is fit on proper-train rows (plus a ridge difficulty model on |train residual|);
  * split-conformal quantiles are taken on calibration rows for each alpha:
      abs   : score |y - yhat|,           interval yhat +- q
      norm  : score |y - yhat| / sigma(x), interval yhat +- q * sigma(x)   (locally adaptive)
      naive : uncalibrated in-sample train-residual quantile (baseline, no conformal guarantee)
    with q the ceil((n + 1)(1 - alpha))-th smallest calibration score;
  * empirical coverage, mean width, per-shelter worst-group coverage are reported on test rows;
  * urgency queue: CRITICAL top 10 %, HIGH next 20 %, STANDARD rest, ranking pets by point prediction (uncalibrated)
    vs by conformal upper bound (norm method), scored against the true long-stay set (top 30 % true wait).

CLI:  --demo-cohort [--seed N] [--alpha 0.10,0.20] [--shelters 8] [--per-shelter 60] [--format json|md]
Exit codes: 0 ok, 2 refused input (one "REFUSED: <reason>" line on stderr, empty stdout).
"""

import argparse
import json
import math
import random
import sys

FEATURES = ("age_months", "is_dog", "vaccinated", "neutered", "photo_quality", "log_desc_words", "fee_flag")
TIERS = (("CRITICAL", 0.10), ("HIGH", 0.20), ("STANDARD", 0.70))
RIDGE_LAMBDA = 1.0
N_FOLDS = 4


class Refused(Exception):
    """Raised for invalid input; mapped to exit code 2."""


def _gauss(rng):
    """Box-Muller standard normal from rng.random() only (stable across Python versions)."""
    u1 = rng.random()
    u2 = rng.random()
    return math.sqrt(-2.0 * math.log(1.0 - u1)) * math.cos(2.0 * math.pi * u2)


def make_cohort(seed, n_shelters, per_shelter):
    """Return a list of synthetic rows (dicts) with shelter group shift."""
    rng = random.Random(seed)
    rows = []
    for g in range(n_shelters):
        shelter = "SYN-SH-%02d" % (g + 1)
        offset = 9.0 * _gauss(rng)
        noise = 5.0 + 9.0 * rng.random()
        photo_shift = 0.25 * (rng.random() - 0.5)
        for i in range(per_shelter):
            age = min(180.0, max(1.0, math.exp(2.3 + 1.0 * _gauss(rng))))
            is_dog = 1.0 if rng.random() < 0.55 else 0.0
            vacc = 1.0 if rng.random() < 0.6 else 0.0
            neut = 1.0 if rng.random() < 0.35 else 0.0
            photo = min(1.0, max(0.0, 0.55 + photo_shift + 0.2 * _gauss(rng)))
            words = max(0.0, 3.6 + 0.8 * _gauss(rng))
            fee = 1.0 if rng.random() < 0.25 else 0.0
            mean = (38.0 + 0.22 * age + 6.0 * is_dog - 5.0 * vacc - 3.0 * neut - 30.0 * photo - 3.5 * words
                    + 4.0 * fee + offset)
            scale = noise * (0.6 + 0.8 * (1.0 - photo))
            y = max(0.0, mean + scale * _gauss(rng))
            rows.append({
                "id": "SYN-MY-%04d" % (g * per_shelter + i + 1),
                "shelter": shelter,
                "x": [age, is_dog, vacc, neut, photo, words, fee],
                "y": y,
            })
    return rows


def _solve(a, b):
    """Gaussian elimination with partial pivoting for a small dense system."""
    n = len(b)
    m = [list(a[i]) + [b[i]] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        pv = m[col][col]
        if abs(pv) < 1e-12:
            raise ValueError("singular system")
        for r in range(n):
            if r != col:
                f = m[r][col] / pv
                if f:
                    for c in range(col, n + 1):
                        m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


class Ridge:
    """Standardized ridge regression with an unpenalized intercept."""

    def fit(self, xs, ys, lam=RIDGE_LAMBDA):
        n = len(xs)
        d = len(xs[0])
        self.mu = [sum(x[j] for x in xs) / n for j in range(d)]
        self.sd = []
        for j in range(d):
            v = sum((x[j] - self.mu[j]) ** 2 for x in xs) / n
            self.sd.append(math.sqrt(v) if v > 1e-12 else 1.0)
        z = [[(x[j] - self.mu[j]) / self.sd[j] for j in range(d)] for x in xs]
        ybar = sum(ys) / n
        a = [[sum(zi[p] * zi[q] for zi in z) + (lam if p == q else 0.0) for q in range(d)] for p in range(d)]
        b = [sum(zi[p] * (y - ybar) for zi, y in zip(z, ys)) for p in range(d)]
        self.w = _solve(a, b)
        self.b0 = ybar
        return self

    def predict(self, x):
        return self.b0 + sum(self.w[j] * (x[j] - self.mu[j]) / self.sd[j] for j in range(len(x)))


def conformal_quantile(scores, alpha):
    """ceil((n + 1)(1 - alpha))-th smallest score; inf if that rank exceeds n."""
    n = len(scores)
    k = int(math.ceil((n + 1) * (1.0 - alpha) - 1e-12))
    if k > n:
        return float("inf")
    return sorted(scores)[k - 1]


def group_folds(shelters, seed):
    """Deterministic shelter-disjoint (train, cal, test) shelter sets for each of N_FOLDS folds."""
    order = sorted(shelters)
    random.Random(seed * 7919 + 13).shuffle(order)
    folds = [sorted(order[k::N_FOLDS]) for k in range(N_FOLDS)]
    plan = []
    for k in range(N_FOLDS):
        test = folds[k]
        cal = folds[(k + 1) % N_FOLDS]
        train = sorted(s for j, f in enumerate(folds) if j not in (k, (k + 1) % N_FOLDS) for s in f)
        plan.append({"train": train, "cal": cal, "test": test})
    return plan


def _assign_tiers(keys):
    """keys: list of (score, id). Higher score = more urgent. Returns id -> tier."""
    ranked = sorted(keys, key=lambda t: (-t[0], t[1]))
    n = len(ranked)
    out = {}
    cut_c = int(round(n * TIERS[0][1]))
    cut_h = cut_c + int(round(n * TIERS[1][1]))
    for i, (_, pid) in enumerate(ranked):
        out[pid] = "CRITICAL" if i < cut_c else ("HIGH" if i < cut_h else "STANDARD")
    return out


def run(seed=847, alphas=(0.10, 0.20), n_shelters=8, per_shelter=60):
    rows = make_cohort(seed, n_shelters, per_shelter)
    by_shelter = {}
    for r in rows:
        by_shelter.setdefault(r["shelter"], []).append(r)
    plan = group_folds(list(by_shelter), seed)
    preds = []
    fold_meta = []
    for k, f in enumerate(plan):
        tr = [r for s in f["train"] for r in by_shelter[s]]
        ca = [r for s in f["cal"] for r in by_shelter[s]]
        te = [r for s in f["test"] for r in by_shelter[s]]
        model = Ridge().fit([r["x"] for r in tr], [r["y"] for r in tr])
        tr_res = [abs(r["y"] - model.predict(r["x"])) for r in tr]
        diff = Ridge().fit([r["x"] for r in tr], tr_res)

        def sigma(x, diff=diff):
            return max(1.0, diff.predict(x))

        ca_abs = [abs(r["y"] - model.predict(r["x"])) for r in ca]
        ca_norm = [abs(r["y"] - model.predict(r["x"])) / sigma(r["x"]) for r in ca]
        qs = {}
        for a in alphas:
            qs[a] = {
                "abs": conformal_quantile(ca_abs, a),
                "norm": conformal_quantile(ca_norm, a),
                "naive": sorted(tr_res)[min(len(tr_res) - 1, int(math.floor(len(tr_res) * (1.0 - a))))],
            }
        fold_meta.append({"fold": k, "n_cal": len(ca), "n_test": len(te), "n_train": len(tr),
                          "shelters_cal": f["cal"], "shelters_test": f["test"], "shelters_train": f["train"],
                          "q": {"%.2f" % a: {m: round(v, 4) for m, v in sorted(qs[a].items())} for a in alphas}})
        for r in te:
            yhat = model.predict(r["x"])
            sg = sigma(r["x"])
            iv = {}
            for a in alphas:
                q = qs[a]
                iv[a] = {
                    "abs": (yhat - q["abs"], yhat + q["abs"]),
                    "norm": (yhat - q["norm"] * sg, yhat + q["norm"] * sg),
                    "naive": (yhat - q["naive"], yhat + q["naive"]),
                }
            preds.append({"id": r["id"], "shelter": r["shelter"], "y": r["y"], "yhat": yhat, "iv": iv})
    return summarize(preds, fold_meta, alphas, seed, n_shelters, per_shelter)


def _r(x):
    return round(x, 4)


def summarize(preds, fold_meta, alphas, seed, n_shelters, per_shelter):
    methods = ("abs", "norm", "naive")
    table = []
    for a in alphas:
        for m in methods:
            cov = []
            wid = []
            per = {}
            for p in preds:
                lo, hi = p["iv"][a][m]
                lo = max(0.0, lo)
                hit = 1.0 if lo <= p["y"] <= hi else 0.0
                cov.append(hit)
                wid.append(hi - lo)
                per.setdefault(p["shelter"], []).append(hit)
            per_cov = {s: _r(sum(v) / len(v)) for s, v in sorted(per.items())}
            worst = min(per_cov.items(), key=lambda kv: (kv[1], kv[0]))
            table.append({
                "alpha": "%.2f" % a, "method": m, "target": _r(1.0 - a),
                "coverage": _r(sum(cov) / len(cov)), "mean_width_days": _r(sum(wid) / len(wid)),
                "worst_shelter": worst[0], "worst_shelter_coverage": worst[1], "per_shelter_coverage": per_cov,
            })
    a0 = min(alphas)
    truth = sorted(preds, key=lambda p: (-p["y"], p["id"]))
    n_long = int(round(len(preds) * 0.30))
    long_ids = set(p["id"] for p in truth[:n_long])
    point = _assign_tiers([(p["yhat"], p["id"]) for p in preds])
    conf = _assign_tiers([(p["iv"][a0]["norm"][1], p["id"]) for p in preds])

    def queue_stats(tiers):
        flagged = [pid for pid, t in tiers.items() if t != "STANDARD"]
        crit = [pid for pid, t in tiers.items() if t == "CRITICAL"]
        return {
            "critical_precision_long_stay": _r(sum(1 for i in crit if i in long_ids) / max(1, len(crit))),
            "flagged": len(flagged),
            "recall_long_stay_in_critical_high": _r(sum(1 for i in flagged if i in long_ids) / max(1, n_long)),
            "tier_counts": {t: sum(1 for v in tiers.values() if v == t) for t, _ in TIERS},
        }

    moved = sum(1 for pid in point if point[pid] != conf[pid])
    top = sorted(preds, key=lambda p: (-p["iv"][a0]["norm"][1], p["id"]))[:5]
    return {
        "schema": "pf58-triage-conformal-v1",
        "synthetic_only": True,
        "cohort": {"seed": seed, "shelters": n_shelters, "per_shelter": per_shelter, "rows": len(preds),
                   "features": list(FEATURES), "target": "days_to_adoption (synthetic)"},
        "protocol": {"folds": N_FOLDS, "ridge_lambda": RIDGE_LAMBDA, "alphas": ["%.2f" % a for a in alphas],
                     "quantile_rule": "ceil((n+1)(1-alpha))-th smallest calibration score"},
        "folds": fold_meta,
        "intervals": table,
        "urgency": {
            "alpha": "%.2f" % a0, "long_stay_definition": "top 30% true wait", "long_stay_n": n_long,
            "point_ranking": queue_stats(point), "conformal_upper_ranking": queue_stats(conf),
            "pets_changing_tier": moved,
            "top5_conformal_queue": [{"id": p["id"], "shelter": p["shelter"], "tier": conf[p["id"]],
                                      "point_days": _r(p["yhat"]),
                                      "upper_days": _r(p["iv"][a0]["norm"][1])} for p in top],
        },
    }


def to_markdown(res):
    out = ["# PF58 shelter triage: GroupCV split-conformal summary (synthetic)", ""]
    c = res["cohort"]
    out.append("Cohort: seed %d, %d shelters x %d pets = %d rows; %d shelter-disjoint folds." % (
        c["seed"], c["shelters"], c["per_shelter"], c["rows"], res["protocol"]["folds"]))
    out.append("")
    out.append("| alpha | method | target | coverage | mean width (days) | worst shelter | worst cov |")
    out.append("|---|---|---|---|---|---|---|")
    for t in res["intervals"]:
        out.append("| %s | %s | %.4f | %.4f | %.4f | %s | %.4f |" % (
            t["alpha"], t["method"], t["target"], t["coverage"], t["mean_width_days"], t["worst_shelter"],
            t["worst_shelter_coverage"]))
    u = res["urgency"]
    out.append("")
    out.append("Urgency queue (alpha %s, long stay = %s, n=%d):" % (u["alpha"], u["long_stay_definition"],
                                                                     u["long_stay_n"]))
    out.append("")
    out.append("| ranking | CRITICAL precision | recall in CRITICAL+HIGH |")
    out.append("|---|---|---|")
    for key, label in (("point_ranking", "point (uncalibrated)"), ("conformal_upper_ranking", "conformal upper")):
        q = u[key]
        out.append("| %s | %.4f | %.4f |" % (label, q["critical_precision_long_stay"],
                                             q["recall_long_stay_in_critical_high"]))
    out.append("")
    out.append("Pets changing tier: %d." % u["pets_changing_tier"])
    return "\n".join(out) + "\n"


def _parse_alphas(raw):
    vals = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            v = float(part)
        except ValueError:
            raise Refused("alpha %r is not a number" % part)
        if not (0.05 <= v <= 0.50) or v != v:
            raise Refused("alpha must be in [0.05, 0.50] (keeps the conformal rank finite)")
        vals.append(round(v, 4))
    if not vals:
        raise Refused("no alpha given")
    if len(set(vals)) != len(vals):
        raise Refused("duplicate alpha")
    return tuple(sorted(vals))


def main(argv=None):
    ap = argparse.ArgumentParser(description="GroupCV split-conformal shelter triage calibrator (synthetic).")
    ap.add_argument("--demo-cohort", action="store_true")
    ap.add_argument("--seed", type=int, default=847)
    ap.add_argument("--alpha", default="0.10,0.20")
    ap.add_argument("--shelters", type=int, default=8)
    ap.add_argument("--per-shelter", type=int, default=60)
    ap.add_argument("--format", choices=("json", "md"), default="json")
    args = ap.parse_args(argv)
    try:
        if not args.demo_cohort:
            raise Refused("--demo-cohort is required (synthetic data only)")
        if not 0 <= args.seed <= 2 ** 31 - 1:
            raise Refused("seed must be in [0, 2^31-1]")
        if not 8 <= args.shelters <= 64:
            raise Refused("shelters must be in [8, 64]")
        if not 20 <= args.per_shelter <= 500:
            raise Refused("per-shelter must be in [20, 500]")
        alphas = _parse_alphas(args.alpha)
    except Refused as exc:
        sys.stderr.write("REFUSED: %s\n" % exc)
        return 2
    res = run(args.seed, alphas, args.shelters, args.per_shelter)
    if args.format == "md":
        sys.stdout.write(to_markdown(res))
    else:
        sys.stdout.write(json.dumps(res, indent=2, sort_keys=True, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
