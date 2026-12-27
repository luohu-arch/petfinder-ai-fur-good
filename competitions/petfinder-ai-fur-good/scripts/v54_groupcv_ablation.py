"""v5.4 CPU-only RescuerID GroupCV ablation against the shipped v5.2.2 heads (research only, 0 GPU).

Baseline metric (exactly as defined in repo code): ROC-AUC of P(AdoptionSpeed >= 3), pooled out-of-fold
over the 5 outer RescuerID-disjoint folds built by src/v2_train.outer_splits(labels, groups, "group"), i.e.
src/model_pipeline.stratified_group_kfold_indices (deterministic, seed 42). The published v5.2.2 figures for
these heads are v5_teacher 0.7072 and v5_student (batch CSV triage) 0.7038 (writeup/WRITEUP_V52.md); the
v5.2.2 release ships that bundle unchanged. Baseline heads are refit here with the repo's own v5 code
(src/v5_cpu_model.py) on the same folds, so every delta is paired.

Candidates, all fit strictly inside the outer training fold (the outer validation fold is never seen):

- x54_teacher: the v5 teacher blocks plus 12 label-free per-listing interactions (X54_NAMES).
- x54_student: the v5 batch student blocks plus x54, distilled from x54_teacher (deployable candidate).
- x54_student_base_teacher: the same student features, distilled from the baseline teacher (isolates x54).
- student_platt_forced / student_isotonic: calibration-only variants of the baseline student, fit on the
  student's inner-group out-of-fold predictions of the training fold (inner folds are the repo's own).

Pre-registered gate (fixed before the run, never tuned on outer folds):
- a deployable student candidate is RECOMMENDED only if its pooled AUC beats the baseline student by
  >= +0.0010 AND it improves AUC on >= 4 of 5 folds;
- a calibration candidate is RECOMMENDED only if pooled log loss AND pooled ECE both improve AND log loss
  improves on >= 4 of 5 folds;
- otherwise the verdict is KEEP_BASELINE_V522 and nothing is exported.

AUC, Brier and ECE come from the repo's src/v2_train._metric_row and are rounded to 4 decimals there, so
per-fold AUC deltas have a 0.0001 resolution; log loss is computed here at 6 decimals.

Every fold asserts zero shared RescuerID between train and validation (outer and inner). The report holds
counts and metrics only: no PetID, no RescuerID, no description text.

Usage:
    <venv python> -B scripts/v54_groupcv_ablation.py run --data <train.csv> --out-json <new.json> [--workers 5]
    python3 -I -B scripts/v54_groupcv_ablation.py check-report --report docs/v54_groupcv_ablation_report.json

`run` needs numpy and scikit-learn (the repo venv); `check-report` and the helpers used by the tests are
stdlib only. `run` refuses, before any compute, an existing --out-json (including a dangling symlink), a
symlinked or missing parent and any target inside data/; `check-report` reads the report with
O_NOFOLLOW, S_ISREG and a size cap (ASCII, LF only, no TAB, single trailing LF) and validates types, bools,
fold-list lengths and finiteness before recomputing the gate.
"""

import argparse
import hashlib
import json
import math
import os
import stat
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
if str(COMP) not in sys.path:
    sys.path.insert(0, str(COMP))

REPORT_SCHEMA = "petfinder-v54-groupcv-ablation/1"
N_SPLITS = 5
SEED = 42
PUBLISHED = {"v5_teacher": 0.7072, "v5_student": 0.7038}
MIN_AUC_GAIN = 0.0010
MIN_FOLDS = 4
BASE_STUDENT = "base_student"
BASE_TEACHER = "base_teacher"
STUDENT_CANDIDATES = ("x54_student", "x54_student_base_teacher")
CAL_CANDIDATES = ("student_platt_forced", "student_isotonic")
REFERENCE = ("x54_teacher",)
ALL_HEADS = (BASE_TEACHER, BASE_STUDENT) + REFERENCE + STUDENT_CANDIDATES + CAL_CANDIDATES

X54_NAMES = (
    "x54_age_whole_years",
    "x54_age_under_3m",
    "x54_care_yes_count",
    "x54_care_unsure_count",
    "x54_young_sterilised",
    "x54_photo_x_video",
    "x54_multi_free",
    "x54_fee_per_photo_log",
    "x54_name_missing",
    "x54_desc_digit_share",
    "x54_photos_ge_5",
    "x54_same_breed_pair",
)
_GENERIC_NAMES = frozenset(("", "no name", "noname", "unknown", "none", "nil", "-", "na", "n/a", "tiada"))


def _f(record, key):
    try:
        v = float(str(record.get(key, "") or "0").strip() or "0")
    except ValueError:
        return 0.0
    return v if math.isfinite(v) else 0.0


def x54_row(record):
    """Label-free features of one listing. Never reads RescuerID, PetID or AdoptionSpeed."""
    age = _f(record, "Age")
    qty = _f(record, "Quantity")
    fee = max(_f(record, "Fee"), 0.0)
    photos = max(_f(record, "PhotoAmt"), 0.0)
    videos = max(_f(record, "VideoAmt"), 0.0)
    care = [_f(record, k) for k in ("Vaccinated", "Dewormed", "Sterilized")]
    name = str(record.get("Name", "") or "").strip().lower()
    desc = str(record.get("Description", "") or "")
    digits = sum(1 for ch in desc if "0" <= ch <= "9")
    b1, b2 = _f(record, "Breed1"), _f(record, "Breed2")
    return [
        1.0 if age >= 12 and age % 12 == 0 else 0.0,
        1.0 if 0 <= age < 3 else 0.0,
        float(sum(1 for c in care if c == 1)),
        float(sum(1 for c in care if c == 3)),
        1.0 if age < 6 and care[2] == 1 else 0.0,
        math.log1p(photos) * (1.0 if videos > 0 else 0.0),
        1.0 if qty > 1 and fee == 0 else 0.0,
        math.log1p(fee) / (1.0 + photos),
        1.0 if name in _GENERIC_NAMES else 0.0,
        digits / max(len(desc), 1),
        1.0 if photos >= 5 else 0.0,
        1.0 if b2 == 0 or b1 == b2 else 0.0,
    ]


def overlap_proof(groups, splits):
    """Return per-fold counts; raise ValueError on any shared group or bad partition."""
    n = len(groups)
    seen_val = [0] * n
    out = []
    for f, (tr, va) in enumerate(splits):
        gt = {groups[i] for i in tr}
        gv = {groups[i] for i in va}
        shared = len(gt & gv)
        if shared:
            raise ValueError("group overlap in fold %d: %d" % (f + 1, shared))
        if set(tr) & set(va):
            raise ValueError("row overlap in fold %d" % (f + 1))
        for i in va:
            seen_val[i] += 1
        out.append({"fold": f + 1, "n_train": len(tr), "n_val": len(va), "train_groups": len(gt),
                    "val_groups": len(gv), "shared_groups": shared})
    if any(c != 1 for c in seen_val):
        raise ValueError("validation folds do not partition the rows")
    return out


def repo_splits(labels, groups):
    from src import model_pipeline as mp
    return mp.stratified_group_kfold_indices(labels, groups, n_splits=N_SPLITS, seed=SEED)


def logloss(y, p):
    s = 0.0
    for t, q in zip(y, p):
        q = min(max(q, 1e-7), 1 - 1e-7)
        s -= math.log(q) if t == 1 else math.log(1 - q)
    return s / len(y)


def gate(per_fold, pooled):
    """Pure function of the metric tables; returns the verdict block."""
    bs = per_fold[BASE_STUDENT]
    out = {"student_candidates": {}, "calibration_candidates": {}}
    for k in STUDENT_CANDIDATES:
        d = [round(c["auc"] - b["auc"], 6) for c, b in zip(per_fold[k], bs)]
        gain = round(pooled[k]["auc"] - pooled[BASE_STUDENT]["auc"], 6)
        ok = gain >= MIN_AUC_GAIN and sum(1 for x in d if x > 0) >= MIN_FOLDS
        out["student_candidates"][k] = {"pooled_auc_delta": gain, "per_fold_auc_delta": d,
                                        "folds_improved": sum(1 for x in d if x > 0),
                                        "recommended": bool(ok)}
    for k in CAL_CANDIDATES:
        d = [round(b["logloss"] - c["logloss"], 6) for c, b in zip(per_fold[k], bs)]
        ll_gain = round(pooled[BASE_STUDENT]["logloss"] - pooled[k]["logloss"], 6)
        ece_gain = round(pooled[BASE_STUDENT]["ece"] - pooled[k]["ece"], 6)
        ok = ll_gain > 0 and ece_gain > 0 and sum(1 for x in d if x > 0) >= MIN_FOLDS
        out["calibration_candidates"][k] = {"pooled_logloss_gain": ll_gain, "pooled_ece_gain": ece_gain,
                                            "per_fold_logloss_gain": d,
                                            "folds_improved": sum(1 for x in d if x > 0),
                                            "recommended": bool(ok)}
    rec = [k for k, v in out["student_candidates"].items() if v["recommended"]]
    rec += [k for k, v in out["calibration_candidates"].items() if v["recommended"]]
    out["recommended"] = sorted(rec)
    out["verdict"] = "ADOPT_CANDIDATE_FOR_REVIEW" if rec else "KEEP_BASELINE_V522"
    return out


# ------------------------------------------------------------------ numpy / scikit-learn section (run only)
def _isotonic_fit(z, y):
    order = sorted(range(len(z)), key=lambda i: z[i])
    blocks = []  # [sum_y, count, max_z]
    for i in order:
        blocks.append([float(y[i]), 1.0, z[i]])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] >= blocks[-1][0] / blocks[-1][1]:
            s, c, m = blocks.pop()
            blocks[-1][0] += s
            blocks[-1][1] += c
            blocks[-1][2] = m
    return [b[2] for b in blocks], [b[0] / b[1] for b in blocks]


def _isotonic_apply(model, z):
    import bisect
    ub, val = model
    out = []
    for v in z:
        k = min(bisect.bisect_left(ub, v), len(val) - 1)
        out.append(min(max(val[k], 1e-6), 1 - 1e-6))
    return out


_W = {}


def _worker_init(records):
    from src import v5_cpu_model as v5
    _W["data"] = v5.V5Data(records, strict_privacy=True)


def _fold(args):
    f, tr, va = args
    import numpy as np
    from sklearn.ensemble import GradientBoostingRegressor
    from src import v2_train as v2
    from src import v5_cpu_model as v5
    data = _W["data"]
    quiet = lambda m: None  # noqa: E731
    inner_raw = v5._inner(data, tr)
    pos = {g: k for k, g in enumerate(tr)}
    local_inner = [([pos[i] for i in a], [pos[i] for i in b]) for a, b in inner_raw]
    inner_shared = max(len({data.groups[i] for i in a} & {data.groups[i] for i in b}) for a, b in inner_raw)
    if inner_shared:
        raise ValueError("inner group overlap")
    with v5._single_thread():
        text_tr, text_va, _ = v2.text_logits_for_fold(data.base, list(tr), list(va), "group")
    blocks, _ = v5.build_blocks(data, tr, va, text_tr, text_va, log=quiet)
    x54 = np.asarray([x54_row(r) for r in data.records], dtype=np.float64)
    blocks["x54"] = (x54[np.asarray(tr)], x54[np.asarray(va)])

    def stack(fams, side):
        return np.hstack([blocks[k][side] for k in fams])

    t_fams = ("v2", "te", "mtext", "svd", "shelter")
    s_fams = tuple(v5.STUDENT_BATCH_BLOCKS)
    ytr = data.y[np.asarray(tr)]
    preds = {}
    tb = v5.fit_teacher(data, tr, stack(t_fams, 0))
    preds[BASE_TEACHER] = v5._sig(v5.teacher_z(tb, stack(t_fams, 1)))
    sb = v5.fit_student(stack(s_fams, 0), tb["oof_z"], ytr, inner_folds=local_inner)
    preds[BASE_STUDENT] = v5._sig(v5.student_z(sb, stack(s_fams, 1)))
    raw_va = sb["gbr"].predict(stack(s_fams, 1))
    xs = stack(s_fams, 0)
    oof = np.zeros(len(tr))
    with v5._single_thread():
        for a, b in local_inner:
            oof[b] = GradientBoostingRegressor(**v5.STUDENT_PARAMS).fit(xs[a], tb["oof_z"][a]).predict(xs[b])
    pa, pb = v2._fit_platt(oof, ytr)
    preds["student_platt_forced"] = v5._sig(pa + pb * raw_va)
    iso = _isotonic_fit(oof.tolist(), ytr.tolist())
    preds["student_isotonic"] = np.asarray(_isotonic_apply(iso, raw_va.tolist()))
    tc = v5.fit_teacher(data, tr, stack(t_fams + ("x54",), 0))
    preds["x54_teacher"] = v5._sig(v5.teacher_z(tc, stack(t_fams + ("x54",), 1)))
    xs54 = stack(s_fams + ("x54",), 0)
    sc = v5.fit_student(xs54, tc["oof_z"], ytr, inner_folds=local_inner)
    preds["x54_student"] = v5._sig(v5.student_z(sc, stack(s_fams + ("x54",), 1)))
    sx = v5.fit_student(xs54, tb["oof_z"], ytr, inner_folds=local_inner)
    preds["x54_student_base_teacher"] = v5._sig(v5.student_z(sx, stack(s_fams + ("x54",), 1)))
    return f, {k: [float(x) for x in v] for k, v in preds.items()}, inner_shared


def _metrics(y, p):
    from src import v2_train as v2
    row = v2._metric_row(y, p)
    return {"auc": round(float(row["roc_auc"]), 6), "brier": round(float(row["brier_score"]), 6),
            "ece": round(float(row["calibration_ece"]), 6), "logloss": round(logloss(y, p), 6)}


def run(data_path, out_json, workers):
    from src import model_pipeline as mp
    from src import v5_cpu_model as v5
    raw = Path(data_path).read_bytes()
    records = mp.load_csv_dataset(Path(data_path))
    mp.validate_schema(records, require_target=True)
    t0 = time.time()
    data = v5.V5Data(records, strict_privacy=True)
    labels = [int(v) for v in data.labels]
    groups = list(data.groups)
    splits = repo_splits(labels, groups)
    proof = overlap_proof(groups, splits)
    jobs = [(f, list(tr), list(va)) for f, (tr, va) in enumerate(splits)]
    import multiprocessing as mpc
    ctx = mpc.get_context("spawn")
    with ctx.Pool(min(workers, len(jobs)), initializer=_worker_init, initargs=(records,)) as pool:
        res = {f: (p, s) for f, p, s in pool.map(_fold, jobs)}
    y = [int(v) for v in data.y.tolist()]
    n = len(y)
    per_fold = {k: [] for k in ALL_HEADS}
    oof = {k: [None] * n for k in ALL_HEADS}
    for f, (tr, va) in enumerate(splits):
        preds, inner_shared = res[f]
        proof[f]["inner_shared_groups_max"] = inner_shared
        yv = [y[i] for i in va]
        for k in ALL_HEADS:
            per_fold[k].append(_metrics(yv, preds[k]))
            for i, p in zip(va, preds[k]):
                oof[k][i] = p
    pooled = {k: _metrics(y, oof[k]) for k in ALL_HEADS}
    report = {
        "schema": REPORT_SCHEMA,
        "identity": "luohu-arch",
        "gpu_hours": 0.0,
        "metric": "ROC-AUC of P(AdoptionSpeed>=3), pooled out-of-fold over 5 outer RescuerID-disjoint folds "
                  "(src/v2_train.outer_splits 'group' -> src/model_pipeline.stratified_group_kfold_indices, seed 42)",
        "published_v522": PUBLISHED,
        "task_quoted_baseline_note": "The figures 0.7065 / 0.7021 quoted in the task brief do not appear in repo "
                                     "code, docs or Writeups; the repo-defined v5.2.2 heads are 0.7072 / 0.7038.",
        "data": {"rows": n, "groups": len(set(groups)), "positives": sum(y),
                 "train_csv_sha256": hashlib.sha256(raw).hexdigest()},
        "x54_features": list(X54_NAMES),
        "overlap_proof": proof,
        "per_fold": per_fold,
        "pooled": pooled,
        "gate_rule": {"min_auc_gain": MIN_AUC_GAIN, "min_folds_improved": MIN_FOLDS},
        "gate": gate(per_fold, pooled),
        "elapsed_s_cpu_wall": round(time.time() - t0, 1),
        "versions": {"python": sys.version.split()[0]},
    }
    import numpy
    import sklearn
    report["versions"].update({"numpy": numpy.__version__, "sklearn": sklearn.__version__})
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    fd = os.open(str(out_json), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w", encoding="ascii", newline="\n") as fh:
        fh.write(text)
    for k in ALL_HEADS:
        print("%-26s AUC=%.6f logloss=%.6f ECE=%.6f" % (k, pooled[k]["auc"], pooled[k]["logloss"],
                                                        pooled[k]["ece"]))
    print(report["gate"]["verdict"])
    return 0


# ------------------------------------------------------------------ stdlib report check
def _reject_constant(name):
    raise ValueError("non-finite JSON constant")


def _no_dupes(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate JSON key")
        out[k] = v
    return out


MAX_REPORT_BYTES = 4 * 1024 * 1024
METRIC_KEYS = ("auc", "brier", "ece", "logloss")


def _no_symlink_walk(path):
    """lstat every component of the absolute path; ValueError on a symlink (missing parts are allowed)."""
    p = Path(os.path.abspath(str(path)))
    cur = Path(p.anchor)
    for part in p.parts[1:]:
        cur = cur / part
        try:
            st = os.lstat(str(cur))
        except FileNotFoundError:
            return p
        if stat.S_ISLNK(st.st_mode):
            raise ValueError("symlink in path")
    return p


def refuse_out_json(path):
    """Reason to refuse --out-json before any compute, or None: existing entry (even a dangling symlink),
    symlinked or missing parent, non-directory parent, or a target inside data/."""
    if not path:
        return "empty --out-json"
    p = Path(os.path.abspath(str(path)))
    if os.path.lexists(str(p)):
        return "--out-json exists"
    try:
        _no_symlink_walk(p.parent)
    except ValueError:
        return "--out-json path has a symlinked component"
    if not p.parent.is_dir():
        return "--out-json parent is not a directory"
    data_dir = os.path.realpath(str(COMP / "data"))
    target = os.path.join(os.path.realpath(str(p.parent)), p.name)
    if target == data_dir or target.startswith(data_dir + os.sep):
        return "--out-json inside data/"
    return None


def load_report(path):
    p = _no_symlink_walk(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(str(p), flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_REPORT_BYTES:
            raise ValueError("report must be a regular file within the size cap")
        chunks, total = [], 0
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            chunks.append(b)
            total += len(b)
            if total > MAX_REPORT_BYTES:
                raise ValueError("report oversize")
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if (any(b > 127 for b in data) or b"\r" in data or b"\t" in data or not data.endswith(b"\n")
            or data.endswith(b"\n\n")):
        raise ValueError("report must be ASCII, LF only, no TAB, single trailing LF")
    return json.loads(data.decode("ascii"), parse_constant=_reject_constant, object_pairs_hook=_no_dupes)


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _metric_row(row):
    return isinstance(row, dict) and all(k in row and _num(row[k]) for k in METRIC_KEYS)


def _structure_errors(rep):
    """Type/shape checks run before any arithmetic: a non-dict root, bools posing as numbers, truncated or
    padded per-fold lists and non-finite metrics are all refused."""
    errors = []
    if not _num(rep.get("gpu_hours")):
        errors.append("gpu_hours_type")
    proof = rep.get("overlap_proof")
    if not isinstance(proof, list) or not all(isinstance(p, dict) for p in proof):
        errors.append("overlap_proof_type")
    else:
        for p in proof:
            if not all(_int(p.get(k)) for k in ("fold", "n_val", "shared_groups", "inner_shared_groups_max")):
                errors.append("overlap_proof_field_type_%s" % p.get("fold"))
    data = rep.get("data")
    if not isinstance(data, dict) or not _int(data.get("rows")):
        errors.append("data_rows_type")
    per_fold, pooled = rep.get("per_fold"), rep.get("pooled")
    if not isinstance(per_fold, dict) or not isinstance(pooled, dict):
        errors.append("metrics_type")
        return errors
    for k, rows in per_fold.items():
        if not isinstance(rows, list) or len(rows) != N_SPLITS:
            errors.append("per_fold_len_%s" % k)
        elif not all(_metric_row(r) for r in rows):
            errors.append("per_fold_value_%s" % k)
    for k, row in pooled.items():
        if not _metric_row(row):
            errors.append("pooled_value_%s" % k)
    if not isinstance(rep.get("gate"), dict):
        errors.append("gate_type")
    if _stray_bool(rep, None):
        errors.append("bool_as_number")
    return errors


def _stray_bool(obj, key):
    """True when a JSON bool appears anywhere except as a gate "recommended" flag."""
    if isinstance(obj, bool):
        return key != "recommended"
    if isinstance(obj, dict):
        return any(_stray_bool(v, k) for k, v in obj.items())
    if isinstance(obj, list):
        return any(_stray_bool(v, key) for v in obj)
    return False


def check_report(rep):
    if not isinstance(rep, dict):
        return {"ok": False, "errors": ["root_type"], "verdict": None, "status": "V54_GROUPCV_REPORT_NO_GO"}
    errors = []
    if rep.get("schema") != REPORT_SCHEMA:
        errors.append("schema")
    if rep.get("identity") != "luohu-arch":
        errors.append("identity")
    struct = _structure_errors(rep)
    errors += struct
    if rep.get("gpu_hours") != 0.0 or isinstance(rep.get("gpu_hours"), bool):
        errors.append("gpu_hours")
    if struct:
        return {"ok": False, "errors": errors, "verdict": None, "status": "V54_GROUPCV_REPORT_NO_GO"}
    proof = rep["overlap_proof"]
    if len(proof) != N_SPLITS:
        errors.append("fold_count")
    for p in proof:
        if p["shared_groups"] != 0 or p["inner_shared_groups_max"] != 0:
            errors.append("overlap_fold_%s" % p["fold"])
    if sum(p["n_val"] for p in proof) != rep["data"]["rows"]:
        errors.append("partition")
    per_fold, pooled = rep["per_fold"], rep["pooled"]
    if set(per_fold) != set(ALL_HEADS) or set(pooled) != set(ALL_HEADS):
        errors.append("heads")
    else:
        if gate(per_fold, pooled) != rep["gate"]:
            errors.append("gate_mismatch")
        for k in (BASE_TEACHER, BASE_STUDENT):
            pub = PUBLISHED["v5_teacher" if k == BASE_TEACHER else "v5_student"]
            if abs(pooled[k]["auc"] - pub) > 0.0006:
                errors.append("baseline_not_reproduced_%s" % k)
    return {"ok": not errors, "errors": errors,
            "verdict": rep["gate"].get("verdict"), "status": "V54_GROUPCV_REPORT_GO" if not errors
            else "V54_GROUPCV_REPORT_NO_GO"}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="v54_groupcv_ablation.py")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run")
    r.add_argument("--data", required=True)
    r.add_argument("--out-json", required=True)
    r.add_argument("--workers", type=int, default=5)
    c = sub.add_parser("check-report")
    c.add_argument("--report", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "run":
        why = refuse_out_json(args.out_json)
        if why is not None:
            sys.stderr.write("refused: %s\n" % why)
            return 2
        return run(args.data, args.out_json, max(1, min(args.workers, N_SPLITS)))
    if args.cmd == "check-report":
        try:
            rep = load_report(args.report)
        except (OSError, ValueError) as exc:
            sys.stderr.write("refused: %s\n" % type(exc).__name__)
            return 2
        res = check_report(rep)
        sys.stdout.write(json.dumps(res, sort_keys=True) + "\n")
        return 0 if res["ok"] else 1
    ap.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
