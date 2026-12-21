#!/usr/bin/env python3
"""v4: Micro-CNN student distilled from the frozen MobileNetV3-Small teacher.

What runs
---------
1. One decode per listing photo (`<PetID>-1.jpg` .. `-5.jpg`, Photo Count > 0
   only): a 64x64 squash for the student, cover-photo quality metrics for the
   v3_cover stack, and (optionally) a frozen-teacher embedding from LOCAL weights.
2. Strict RescuerID-grouped outer 5-fold CV (zero shared rescuers, asserted on
   every outer and inner split). Inside each training fold:
     * the teacher-embedding PCA target is fit on training-fold photos only;
     * the student is trained on training-fold photos only: BCE on the pet's
       label + MSE to the standardized teacher PCA projection;
     * training-row student logits are out-of-fold (inner grouped folds aligned
       with `v2_train.inner_splits`, the same folds the stacker uses), and
       validation rows are scored by a student fit on the whole training fold;
     * every logit comes from the EXPORTED int8 model (`micro_cnn.reference_forward`),
       i.e. exactly what the browser would run.
   The paired v3_cover stack (same folds, same text logits) is re-fit in the
   same run, and `v4_student` = v3_cover features + `student_cnn_logit`.
3. A fail-closed promotion gate (`promotion_gate`). The v4 bundle may replace
   the deployed `v3_cover` bundle ONLY if every check passes, including a real
   Kaggle-data GroupCV ROC-AUC strictly above 0.6895. Any exception, synthetic
   data, or missing number means "rejected".

Nothing here downloads anything; torch is optional (GPU trainer), numpy is the
reference trainer used offline. PetID is a file key only and RescuerID only a
split key: neither is stored in any output.
"""

from __future__ import annotations

import json
import math
import re
import statistics
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

_COMP_DIR = Path(__file__).resolve().parent.parent
if str(_COMP_DIR) not in sys.path:
    sys.path.insert(0, str(_COMP_DIR))

from src import image_quality as iq  # noqa: E402
from src import micro_cnn as mc  # noqa: E402
from src import model_pipeline as mp  # noqa: E402
from src import v2_features as vf  # noqa: E402
from src import v2_train as vt  # noqa: E402
from src import v3_features as v3f  # noqa: E402
from src import v3_train as v3t  # noqa: E402
from src import vision_distill as vd  # noqa: E402

ML_STACK_AVAILABLE = vt.ML_STACK_AVAILABLE and mc.NUMPY_AVAILABLE
if mc.NUMPY_AVAILABLE:
    import numpy as np  # type: ignore
if ML_STACK_AVAILABLE:
    import sklearn  # type: ignore

STUDENT_COL = "student_cnn_logit"
STUDENT_LOGIT_CLAMP = 20.0
V3_COVER_GROUP_AUC = 0.6895  # deployed v3_cover GroupCV ROC-AUC (T4 x2 run, commit 0e16ad3)
V3_COVER_BYTES = 137_596
TEACHER_GROUP_AUC = 0.7001  # server-only v3_vision_teacher reference (not browser-deployable)
MAX_BUNDLE_BYTES = v3t.MAX_V3_WEIGHTS_BYTES
SCHEMA_VERSION = "3.1"  # v3 bundle format + `student_cnn` block (engines read major "3")
MODEL_TYPE = "v4_micro_cnn_student_gbdt_blend"
STAGE_LABELS_V4 = {
    "v3_cover": "v3_cover re-fit in this run (paired baseline: same folds, same text logits)",
    "v4_student": "+ int8 Micro-CNN cover logit distilled from the frozen MobileNetV3-Small teacher",
}
MIN_REAL_COVER_ROWS = 10_000  # the official train_images give 14,652 listings with photos
PARITY_TOL = 1e-6
EXPECTED_REAL_ROWS = 14_993
EXPECTED_REAL_PHOTOS = 46_503
OOF_CSV_NAME = "oof_predictions.csv"  # PetID,y_true,y_prob for src/fairness_audit.py --oof-csv
OOF_CSV_COLUMNS = ("PetID", "y_true", "y_prob")
_PETID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def require_ml_stack() -> None:
    vt.require_ml_stack()
    if not mc.NUMPY_AVAILABLE:  # pragma: no cover
        raise RuntimeError("numpy is required for the v4 Micro-CNN student")


# --------------------------------------------------------------------------
# Browser-mirroring scorer for v4 bundles (stdlib; mirrors fur_good_v3.js)
# --------------------------------------------------------------------------


def student_feature_value(record: Mapping[str, Any], artifact: Mapping[str, Any]) -> float:
    """Mirrors fur_good_v3.js studentFeatureValue.

    Photo Count gate: PhotoAmt missing or <= 0 -> 0.0 (a stray upload is never
    scored). PhotoAmt > 0 without a scored cover -> the training median logit.
    """
    photo = vf.strict_number(record.get("PhotoAmt"))
    if photo is None or photo <= 0.0:
        return 0.0
    val = vf.strict_number(record.get(STUDENT_COL))
    if val is None:
        block = artifact.get("student_cnn") or {}
        return float(block.get("median_logit", 0.0))
    return max(-STUDENT_LOGIT_CLAMP, min(STUDENT_LOGIT_CLAMP, float(val)))


def score_components_v4(record: Mapping[str, Any], artifact: Mapping[str, Any]) -> Dict[str, Any]:
    """v3_features.score_components plus the `student_cnn_logit` column (v4 bundles)."""
    image_trained = bool(artifact.get("image_features_trained", False))
    album_trained = bool(artifact.get("album_features_trained", False)) and v3f.is_v3_artifact(artifact)
    rec = vf.sanitize_record(v3f.normalize_photo_inputs(record))
    norm = vf.normalize_text(rec.get("Description"))
    t_logit = vf.text_logit_from_artifact(norm, artifact["text_model"])
    feats = v3f.dense_features_v3(
        rec, text_logit=t_logit, include_image=image_trained, image_medians=artifact.get("image_medians"),
        include_album=album_trained, album_medians=artifact.get("album_medians"),
    )
    names = artifact["feature_names"]
    if STUDENT_COL in names:
        feats[STUDENT_COL] = student_feature_value(rec, artifact)
    x = [feats[n] for n in names]
    z_lr, _contribs = vf._linear_logit(x, artifact["linear"])
    z_gb = float(artifact["gbdt"]["base"]) + sum(vf.tree_predict(tree, x) for tree in artifact["gbdt"]["trees"])
    blend = artifact["blend"]
    w = float(blend["w_linear"])
    z_cal = float(blend["platt_a"]) + float(blend["platt_b"]) * (w * z_lr + (1.0 - w) * z_gb)
    return {"x": x, "text_logit": t_logit, "z_linear": z_lr, "z_gbdt": z_gb, "z_calibrated": z_cal,
            "probability": vf._sigmoid(z_cal)}


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

DEFAULT_CONFIG: Dict[str, Any] = {
    "epochs": 10,
    "batch_size": 128,
    "lr": 2e-3,
    "proj_weight": 1.0,
    "weight_decay": 1e-4,
    "flip": True,
    "pca_dim": 16,
    "seed": 42,
    "trainer": "auto",  # auto | torch | numpy
}


def make_config(**overrides: Any) -> Dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    unknown = set(overrides) - set(cfg)
    if unknown:
        raise ValueError(f"unknown v4 config keys: {sorted(unknown)}")
    cfg.update(overrides)
    return cfg


# --------------------------------------------------------------------------
# Photo set (one decode per photo)
# --------------------------------------------------------------------------


class PhotoSet:
    """All decoded photos: pixels (M,64,64,3) uint8, owner row, slot, optional teacher (M,D).

    `cover[i]` is the photo index of row i's cover (first decodable photo), or -1.
    `cover_metrics[i]` are the v2.1 quality metrics of that cover (or None).
    """

    def __init__(self, n_rows: int, pixels, owner, slot, teacher=None, cover_metrics=None, stats=None) -> None:
        self.n_rows = int(n_rows)
        self.pixels = np.asarray(pixels, dtype=np.uint8).reshape(-1, mc.INPUT_SIZE, mc.INPUT_SIZE, 3)
        self.owner = np.asarray(owner, dtype=np.int64)
        self.slot = np.asarray(slot, dtype=np.int64)
        self.teacher = None if teacher is None else np.asarray(teacher, dtype=np.float32)
        if self.teacher is not None and len(self.teacher) != len(self.owner):
            raise ValueError("teacher embeddings must align with photos")
        self.cover = np.full(self.n_rows, -1, dtype=np.int64)
        for j in np.lexsort((self.slot, self.owner))[::-1]:
            self.cover[self.owner[j]] = j  # lowest slot wins (iterated last)
        self.cover_metrics = list(cover_metrics) if cover_metrics is not None else [None] * self.n_rows
        self.stats = dict(stats or {})

    def photos_of(self, rows) -> "np.ndarray":
        keep = np.zeros(self.n_rows, dtype=bool)
        keep[np.asarray(rows, dtype=np.int64)] = True
        return np.nonzero(keep[self.owner])[0]

    def public_stats(self) -> Dict[str, Any]:
        return {
            "photos": int(len(self.owner)),
            "rows_with_cover": int((self.cover >= 0).sum()),
            "teacher_dim": None if self.teacher is None else int(self.teacher.shape[1]),
            **{k: v for k, v in self.stats.items() if isinstance(v, (int, float, str, bool))},
        }


def _teacher_input(oriented_rgb_img):
    """Same normalization as vision_distill.preprocess_image, from an already decoded PIL image."""
    from PIL import Image  # type: ignore

    rgb = oriented_rgb_img.resize((vd.IMAGE_SIZE, vd.IMAGE_SIZE), Image.BILINEAR)
    arr = np.asarray(rgb, dtype=np.float32) / 255.0
    arr = (arr - np.asarray(vd.IMAGENET_MEAN, dtype=np.float32)) / np.asarray(vd.IMAGENET_STD, dtype=np.float32)
    return np.transpose(arr, (2, 0, 1))


def extract_photo_set(
    records: Sequence[Mapping[str, Any]],
    images_dir: Path,
    embed_fn: Optional[Callable[[Any], Any]] = None,
    max_photos: int = vd.MAX_PHOTOS,
    batch_size: int = 128,
    log: Callable[[str], None] = lambda *_: None,
) -> PhotoSet:
    """Decodes `<PetID>-1..5.jpg` once each (Photo Count > 0 rows only; PetID is a file key only)."""
    from PIL import Image, ImageOps  # type: ignore

    cap = max(1, min(int(max_photos), vd.MAX_PHOTOS))
    pixels: List[Any] = []
    owner: List[int] = []
    slot: List[int] = []
    teacher: List[Any] = []
    pending: List[Any] = []
    cover_metrics: List[Optional[Dict[str, float]]] = [None] * len(records)
    stats = {"photos_failed": 0, "rows_skipped_photo_count_zero": 0, "teacher_batches": 0}

    def flush() -> None:
        if pending:
            out = np.asarray(embed_fn(np.stack(pending)), dtype=np.float32)
            teacher.extend(list(out))
            pending.clear()
            stats["teacher_batches"] += 1

    t0 = time.time()
    for i, row in enumerate(records):
        if (vf.strict_number(row.get("PhotoAmt")) or 0.0) <= 0.0:
            stats["rows_skipped_photo_count_zero"] += 1
            continue
        pet_id = str(row.get("PetID") or "").strip()
        if not pet_id:
            continue
        for k in range(1, cap + 1):
            path = Path(images_dir) / f"{pet_id}-{k}.jpg"
            if not path.exists():
                continue
            try:
                with Image.open(path) as img:
                    rgb = ImageOps.exif_transpose(img).convert("RGB")
                full = np.asarray(rgb, dtype=np.uint8)
                small = mc.squash_area_rgb(full)
                metrics = None
                if cover_metrics[i] is None:
                    h, w = full.shape[0], full.shape[1]
                    buf, tw, th = iq.area_downsample_rgb(full.tobytes(), w, h, iq.DOWNSAMPLE_MAX_DIM)
                    metrics = v3f.sanitize_photo_metrics(iq.compute_quality_from_rgb(buf, tw, th, w, h))
                    if metrics is None:
                        raise ValueError("invalid cover metrics")
                t_in = _teacher_input(rgb) if embed_fn is not None else None
            except Exception:
                stats["photos_failed"] += 1
                continue
            if metrics is not None:
                cover_metrics[i] = metrics
            pixels.append(small)
            owner.append(i)
            slot.append(k)
            if t_in is not None:
                pending.append(t_in)
                if len(pending) >= batch_size:
                    flush()
            if len(owner) % 5000 == 0:
                log(f"  decoded {len(owner)} photos in {time.time() - t0:.0f}s")
    if embed_fn is not None:
        flush()
    if not owner:
        return PhotoSet(len(records), np.zeros((0, 64, 64, 3), np.uint8), [], [], None, cover_metrics, stats)
    return PhotoSet(
        len(records), np.stack(pixels), owner, slot, np.stack(teacher) if embed_fn is not None else None, cover_metrics, stats
    )


# --------------------------------------------------------------------------
# Prepared data (v3 columns + the student column)
# --------------------------------------------------------------------------


class PreparedDataV4(v3t.PreparedDataV3):
    """PreparedDataV3 built from the cover metrics, plus a `student_cnn_logit` column filled per fold."""

    def __init__(self, records, photos: PhotoSet, strict_privacy: bool = False) -> None:
        album = [[m] if m is not None else [] for m in photos.cover_metrics]
        super().__init__(records, album, strict_privacy=strict_privacy)
        self.X_all = np.hstack([self.X_all, np.zeros((len(self.records), 1))])
        self.full_names = tuple(self.full_names) + (STUDENT_COL,)
        self.col = {name: j for j, name in enumerate(self.full_names)}
        self.photos = photos
        self.has_cover = (photos.cover >= 0) & self.photo_pos


def v4_feature_names(families: Sequence[str] = ()) -> Tuple[str, ...]:
    names = v3f.feature_names_v3(families, image_trained=True) + (STUDENT_COL,)
    mp.AntiLeakageGuard.assert_no_leakage(names)
    return names


# --------------------------------------------------------------------------
# Student training (numpy reference / optional torch GPU trainer)
# --------------------------------------------------------------------------


def fit_teacher_targets(teacher_rows, k: int):
    """Standardize -> PCA(k) -> unit-variance scores, fit on the given (training) photos only."""
    T = np.asarray(teacher_rows, dtype=np.float64)
    mu = T.mean(axis=0)
    sd = T.std(axis=0)
    sd = np.where(sd > 1e-8, sd, 1.0)
    Z = (T - mu) / sd
    k = int(max(1, min(k, Z.shape[0] - 1, Z.shape[1])))
    # Covariance eigendecomposition (D x D, D = 576) instead of a dense (N, D) SVD:
    # same principal axes and singular values (s_i^2 = eigval_i), far less memory.
    evals, evecs = np.linalg.eigh(Z.T @ Z)
    top = np.argsort(evals)[::-1][:k]
    comps = evecs[:, top].T
    # Deterministic sign (eigenvectors are defined up to +-1): largest-|loading| entry positive.
    signs = np.sign(comps[np.arange(k), np.argmax(np.abs(comps), axis=1)])
    comps = comps * np.where(signs == 0, 1.0, signs)[:, None]
    sv = np.sqrt(np.clip(evals[top], 0.0, None))
    scale = sv / math.sqrt(max(1, Z.shape[0] - 1))
    scale = np.where(scale > 1e-8, scale, 1.0)
    return (Z @ comps.T) / scale


def torch_available(require_cuda: bool = True) -> bool:
    try:
        import torch  # type: ignore

        return bool(torch.cuda.is_available()) or not require_cuda
    except Exception:
        return False


def train_student_torch(pixels_u8, labels, targets, cfg: Mapping[str, Any], seed: int, device: str = "cuda:0"):
    """GPU trainer mirroring micro_cnn exactly (same init, layout, loss, L2, LR drop).

    Returns float32 numpy params in micro_cnn layout. A float forward self-check
    against micro_cnn.forward raises if the two implementations ever disagree.
    """
    import torch  # type: ignore
    import torch.nn.functional as F  # type: ignore

    # No global torch.manual_seed here: T4 x2 runs this in two threads at once. All
    # randomness is thread-local (numpy init_params(seed) + the CPU torch.Generator below).
    k = 0 if targets is None else int(np.asarray(targets).shape[1])
    init = mc.init_params(k, seed=seed)
    P = {}
    for name, kind, cin, cout in mc.LAYERS:
        w = init[f"{name}.w"]
        if kind == "conv":
            tw = np.transpose(w, (3, 2, 0, 1))  # [kh,kw,cin,cout] -> [cout,cin,kh,kw]
        elif kind == "dw":
            tw = np.transpose(w.reshape(3, 3, cin), (2, 0, 1))[:, None]  # [9,c] -> [c,1,3,3]
        else:
            tw = w.T[:, :, None, None]  # [cin,cout] -> [cout,cin,1,1]
        P[f"{name}.w"] = torch.tensor(np.ascontiguousarray(tw), dtype=torch.float32, device=device, requires_grad=True)
        P[f"{name}.b"] = torch.tensor(init[f"{name}.b"], dtype=torch.float32, device=device, requires_grad=True)
    heads = ["logit"] + (["proj"] if k else [])
    for h in heads:
        P[f"{h}.w"] = torch.tensor(np.ascontiguousarray(init[f"{h}.w"].T), dtype=torch.float32, device=device, requires_grad=True)
        P[f"{h}.b"] = torch.tensor(init[f"{h}.b"], dtype=torch.float32, device=device, requires_grad=True)
    y_np = np.asarray(labels, dtype=np.float32)
    pos = float(y_np.mean()) if y_np.size else 0.5
    if 0.0 < pos < 1.0:
        with torch.no_grad():
            P["logit.b"].fill_(math.log(pos / (1.0 - pos)))

    def net(xb):
        h = xb
        for name, kind, cin, _cout in mc.LAYERS:
            if kind == "conv":
                h = F.conv2d(h, P[f"{name}.w"], P[f"{name}.b"], stride=2, padding=1)
            elif kind == "dw":
                h = F.conv2d(h, P[f"{name}.w"], P[f"{name}.b"], stride=2, padding=1, groups=cin)
            else:
                h = F.conv2d(h, P[f"{name}.w"], P[f"{name}.b"])
            h = F.relu(h)
        emb = h.mean(dim=(2, 3))
        logit = F.linear(emb, P["logit.w"], P["logit.b"])[:, 0]
        proj = F.linear(emb, P["proj.w"], P["proj.b"]) if k else None
        return logit, proj

    X = torch.as_tensor(np.asarray(pixels_u8, dtype=np.uint8), device=device)
    Y = torch.as_tensor(y_np, device=device)
    T = None if not k else torch.as_tensor(np.asarray(targets, dtype=np.float32), device=device)
    weights = [v for key, v in P.items() if key.endswith(".w")]
    biases = [v for key, v in P.items() if key.endswith(".b")]
    lr = float(cfg["lr"])
    opt = torch.optim.Adam(
        [{"params": weights, "weight_decay": float(cfg["weight_decay"])}, {"params": biases, "weight_decay": 0.0}], lr=lr
    )
    gen = torch.Generator(device="cpu").manual_seed(seed + 1)
    n = X.shape[0]
    epochs = int(cfg["epochs"])
    bs = int(cfg["batch_size"])
    loss: Any = 0.0  # defined even when n == 0 (no batches)
    for ep in range(epochs):
        if ep == max(1, (2 * epochs) // 3):
            for g in opt.param_groups:
                g["lr"] = lr * 0.3
        order = torch.randperm(n, generator=gen).to(device)
        for s in range(0, n, bs):
            idx = order[s : s + bs]
            xb = ((X[idx].float() / 255.0 - mc.PIXEL_MEAN) * mc.PIXEL_SCALE).permute(0, 3, 1, 2)
            if cfg.get("flip", True):
                f = torch.rand(len(idx), generator=gen).to(device) < 0.5
                xb = torch.where(f[:, None, None, None], torch.flip(xb, dims=[3]), xb)
            logit, proj = net(xb)
            loss = F.binary_cross_entropy_with_logits(logit, Y[idx])
            if k:
                loss = loss + float(cfg["proj_weight"]) * F.mse_loss(proj, T[idx])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
        last = float(loss.detach().cpu()) if torch.is_tensor(loss) else float(loss)
        if not math.isfinite(last):
            raise FloatingPointError("non-finite torch student loss")
    out: Dict[str, Any] = {}
    for name, kind, cin, cout in mc.LAYERS:
        tw = P[f"{name}.w"].detach().cpu().numpy()
        if kind == "conv":
            w = np.transpose(tw, (2, 3, 1, 0))
        elif kind == "dw":
            w = np.transpose(tw[:, 0], (1, 2, 0)).reshape(9, cin)
        else:
            w = tw[:, :, 0, 0].T
        out[f"{name}.w"] = np.ascontiguousarray(w, dtype=np.float32)
        out[f"{name}.b"] = P[f"{name}.b"].detach().cpu().numpy().astype(np.float32)
    for h in heads:
        out[f"{h}.w"] = np.ascontiguousarray(P[f"{h}.w"].detach().cpu().numpy().T, dtype=np.float32)
        out[f"{h}.b"] = P[f"{h}.b"].detach().cpu().numpy().astype(np.float32)
    # Self-check: torch float forward == numpy float forward on a few photos.
    m = min(32, n)
    with torch.no_grad():
        xb = ((X[:m].float() / 255.0 - mc.PIXEL_MEAN) * mc.PIXEL_SCALE).permute(0, 3, 1, 2)
        z_t = net(xb)[0].cpu().numpy().astype(np.float64)
    z_np = mc.predict_logits_float({kk: v.astype(np.float64) for kk, v in out.items()}, np.asarray(pixels_u8[:m]))
    if m and float(np.max(np.abs(z_t - z_np))) > 1e-3:
        raise AssertionError("torch and numpy Micro-CNN forward passes disagree")
    return out


class StudentTrainer:
    """Picks the trainer, records which one ran (and any torch -> numpy fallbacks)."""

    def __init__(self, cfg: Mapping[str, Any], devices: Sequence[str] = (), log: Callable[..., None] = print) -> None:
        self.cfg = dict(cfg)
        self.log = log
        choice = self.cfg.get("trainer", "auto")
        self.use_torch = choice == "torch" or (choice == "auto" and torch_available(require_cuda=True))
        self.devices = list(devices) or (["cuda:0"] if self.use_torch else ["cpu"])
        self.runs: Dict[str, int] = {"torch": 0, "numpy": 0, "torch_fallbacks": 0}
        self._runs_lock = threading.Lock()  # train_many runs one thread per GPU

    def _count(self, key: str) -> None:
        with self._runs_lock:
            self.runs[key] += 1

    def backend(self) -> str:
        return "torch" if self.use_torch else "numpy"

    def train(self, pixels_u8, labels, targets, seed: int, device: Optional[str] = None):
        if self.use_torch:
            try:
                params = train_student_torch(pixels_u8, labels, targets, self.cfg, seed, device or self.devices[0])
                self._count("torch")
                return params
            except Exception as exc:  # fail-safe: fall back to the tested numpy reference
                self._count("torch_fallbacks")
                self.log(f"    torch trainer failed ({type(exc).__name__}); using the numpy reference trainer")
        params, _hist = mc.train_student_numpy(
            pixels_u8, labels, targets,
            epochs=self.cfg["epochs"], batch_size=self.cfg["batch_size"], lr=self.cfg["lr"],
            proj_weight=self.cfg["proj_weight"], weight_decay=self.cfg["weight_decay"], flip=self.cfg["flip"], seed=seed,
        )
        self._count("numpy")
        return params

    def train_many(self, jobs: Sequence[Tuple[Any, Any, Any, int]]):
        """Runs independent trainings; with 2+ GPUs (Kaggle T4 x2) one thread per device."""
        if not (self.use_torch and len(self.devices) > 1 and len(jobs) > 1):
            return [self.train(*job) for job in jobs]
        from concurrent.futures import ThreadPoolExecutor

        def run(i_job):
            i, job = i_job
            return self.train(*job, device=self.devices[i % len(self.devices)])

        with ThreadPoolExecutor(max_workers=len(self.devices)) as pool:
            return list(pool.map(run, list(enumerate(jobs))))


def _student_job(data: PreparedDataV4, rows, cfg: Mapping[str, Any], seed: int):
    """(pixels, labels, teacher targets, seed) for the photos of `rows` (training rows only)."""
    ps = data.photos
    rows = np.asarray(rows, dtype=np.int64)
    rows = rows[data.photo_pos[rows]]
    idx = ps.photos_of(rows)
    labels = data.y[ps.owner[idx]].astype(np.float32)
    targets = None
    if ps.teacher is not None and len(idx) > 2:
        targets = fit_teacher_targets(ps.teacher[idx], int(cfg["pca_dim"])).astype(np.float32)
    return ps.pixels[idx], labels, targets, seed


def cover_logits(data: PreparedDataV4, art: Mapping[str, Any], rows) -> "np.ndarray":
    """Exported-model logits for rows with a cover (NaN elsewhere)."""
    rows = np.asarray(rows, dtype=np.int64)
    out = np.full(len(rows), np.nan)
    ok = data.has_cover[rows]
    if ok.any():
        _e, z = mc.reference_forward(art, data.photos.pixels[data.photos.cover[rows[ok]]])
        out[ok] = np.atleast_1d(z)
    return out


def student_column(data: PreparedDataV4, rows, raw_logits, median: float) -> "np.ndarray":
    """Photo Count gate + training-median imputation (same rule as student_feature_value)."""
    rows = np.asarray(rows, dtype=np.int64)
    vals = np.where(np.isfinite(raw_logits), raw_logits, median)
    return np.where(data.photo_pos[rows], vals, 0.0)


def _median_logit(raw) -> float:
    raw = np.asarray(raw, dtype=np.float64)
    raw = raw[np.isfinite(raw)]
    return round(float(np.median(raw)), 8) if raw.size else 0.0


def student_logits_for_fold(
    data: PreparedDataV4, train_idx, val_idx, scheme: str, trainer: StudentTrainer, fold_seed: int
) -> Dict[str, Any]:
    """OOF student column for train rows (inner folds) + full-fold student column for val rows."""
    cfg = trainer.cfg
    train_idx = list(train_idx)
    inner = vt.inner_splits(train_idx, data.labels, data.groups, scheme)
    for tr, va in inner:
        if scheme == "group":
            vt.assert_zero_group_overlap(tr, va, data.groups)
    jobs = [_student_job(data, tr, cfg, fold_seed + 7 * (j + 1)) for j, (tr, _va) in enumerate(inner)]
    jobs.append(_student_job(data, train_idx, cfg, fold_seed))
    params_list = trainer.train_many(jobs)
    arts = [mc.export_student(p) for p in params_list]
    pos = {g: k for k, g in enumerate(train_idx)}
    raw_tr = np.full(len(train_idx), np.nan)
    for (tr, va), art in zip(inner, arts[:-1]):
        raw_tr[[pos[i] for i in va]] = cover_logits(data, art, va)
    med = _median_logit(raw_tr[data.has_cover[np.asarray(train_idx)]])
    raw_va = cover_logits(data, arts[-1], val_idx) if len(val_idx) else np.zeros(0)
    return {
        "train": student_column(data, train_idx, raw_tr, med),
        "val": student_column(data, val_idx, raw_va, med) if len(val_idx) else np.zeros(0),
        "median": med,
        "artifact": arts[-1],
        "params": params_list[-1],
    }


# --------------------------------------------------------------------------
# Paired GroupCV ablation
# --------------------------------------------------------------------------


def run_ablation_v4(
    data: PreparedDataV4,
    trainer: StudentTrainer,
    schemes: Sequence[str] = ("group",),
    families: Sequence[str] = (),
    log: Callable[..., None] = print,
) -> Dict[str, Any]:
    """Paired outer K-fold: identical folds + text logits for v3_cover and v4_student."""
    n = len(data.records)
    stages = ("v3_cover", "v4_student")
    oof = {s: {} for s in stages}
    res: Dict[str, Any] = {"stages": {}, "tree_counts": {}, "fold_metrics": {}, "group_overlap": {}, "student_medians": {}}
    names_cover = v3f.feature_names_v3(families, image_trained=True)
    names_v4 = v4_feature_names(families)
    j_st = names_v4.index(STUDENT_COL)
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
        for s in stages:
            oof[s][scheme] = np.zeros(n)
        trees: Dict[str, List[int]] = {s: [] for s in stages}
        meds: List[float] = []
        for fold, (tr, va) in enumerate(splits):
            if scheme == "group":
                vt.assert_zero_group_overlap(tr, va, data.groups)
            va_a = np.asarray(va)
            t_tr, t_va, _ = vt.text_logits_for_fold(data, tr, va, scheme)
            parts_c = vt.fit_full_stack(data, names_cover, tr, t_tr, scheme)
            oof["v3_cover"][scheme][va_a] = vt.predict_full_stack(parts_c, data.matrix(names_cover, va, t_va, parts_c["img_medians"]))
            st = student_logits_for_fold(data, tr, va, scheme, trainer, int(trainer.cfg["seed"]) + 1000 * (fold + 1))
            parts_s = vt.fit_full_stack(data, names_v4, tr, t_tr, scheme, extra_train={STUDENT_COL: st["train"]})
            X_va = data.matrix(names_v4, va, t_va, parts_s["img_medians"])
            X_va[:, j_st] = st["val"]
            oof["v4_student"][scheme][va_a] = vt.predict_full_stack(parts_s, X_va)
            trees["v3_cover"].append(parts_c["n_trees"])
            trees["v4_student"].append(parts_s["n_trees"])
            meds.append(st["median"])
            log(
                f"  [{scheme}] fold {fold + 1}/{len(splits)}: v3_cover AUC "
                f"{v3t._metrics(data.y[va_a].tolist(), oof['v3_cover'][scheme][va_a])['roc_auc']:.4f} | v4_student AUC "
                f"{v3t._metrics(data.y[va_a].tolist(), oof['v4_student'][scheme][va_a])['roc_auc']:.4f} "
                f"({time.time() - t0:.0f}s, trainer={trainer.backend()})"
            )
        res["tree_counts"][scheme] = trees
        res["student_medians"][scheme] = meds
        res["fold_metrics"][scheme] = {
            s: [v3t._metrics(data.y[np.asarray(va)].tolist(), oof[s][scheme][np.asarray(va)])["roc_auc"] for _, va in splits]
            for s in stages
        }
        log(f"[{scheme}CV] v4 finished in {time.time() - t0:.1f}s")
    for s in stages:
        res["stages"][s] = {"label": STAGE_LABELS_V4[s]}
        for scheme in schemes:
            res["stages"][s][scheme] = v3t._metrics(data.labels, oof[s][scheme])
    res["schemes"] = list(schemes)
    res["trainer_runs"] = dict(trainer.runs)
    res["oof"] = {s: {k: v.tolist() for k, v in d.items()} for s, d in oof.items()}
    return res


# --------------------------------------------------------------------------
# Final fit + export (candidate only; promotion is decided by the gate)
# --------------------------------------------------------------------------


def train_final_v4(
    data: PreparedDataV4,
    trainer: StudentTrainer,
    ablation: Mapping[str, Any],
    *,
    is_synthetic: bool,
    families: Sequence[str] = (),
    log: Callable[..., None] = print,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Final stack + student on all rows. Returns (candidate bundle, student artifact)."""
    all_idx = list(range(len(data.records)))
    scheme = "group"
    oof_text = np.zeros(len(all_idx))
    for tr, va in vt.inner_splits(all_idx, data.labels, data.groups, scheme):
        vt.assert_zero_group_overlap(tr, va, data.groups)
        m = data.text_model().fit([data.docs[i] for i in tr], [data.labels[i] for i in tr], [data.groups[i] for i in tr])
        oof_text[va] = m.decision_function([data.docs[i] for i in va])
    text_model = data.text_model().fit(data.docs, data.labels, data.groups)
    st = student_logits_for_fold(data, all_idx, [], scheme, trainer, int(trainer.cfg["seed"]))
    names = v4_feature_names(families)
    n_trees = int(statistics.median(ablation["tree_counts"]["group"]["v4_student"]))
    parts = vt.fit_full_stack(data, names, all_idx, oof_text, scheme, n_trees=n_trees, extra_train={STUDENT_COL: st["train"]})
    X_ref = data.matrix(names, all_idx[:1], oof_text[:1], parts["img_medians"])
    X_ref[:, names.index(STUDENT_COL)] = st["train"][:1]
    student_art = mc.export_student(
        st["params"],
        meta={
            "teacher": "frozen MobileNetV3-Small embeddings (PCA target) + labels",
            "trainer": trainer.backend(),
            "data_source": "synthetic_fixture" if is_synthetic else "kaggle_historical_csv",
        },
    )
    canonical = "synthetic_fixture" if is_synthetic else "kaggle_historical_csv"
    meds = parts["img_medians"]
    bundle: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "model_type": MODEL_TYPE,
        "data_source": canonical,
        "is_synthetic": bool(is_synthetic),
        "image_features_trained": True,
        "album_features_trained": False,
        "local_train_images_present": True,
        "vision_distill_enabled": data.photos.teacher is not None,
        "deployable_stage": "v4_student",
        "text_families": list(families),
        "verification_tag": (
            "SYNTHETIC_VERIFICATION_ONLY — replace after downloading official Kaggle historical train.csv"
            if is_synthetic else "KAGGLE_HISTORICAL_CSV_TRAINED_V4_CANDIDATE"
        ),
        "banner_message": mp.SYNTHETIC_WEB_BANNER if is_synthetic else None,
        "threshold": 0.5,
        "thresholds": {"high": 0.65, "medium": 0.40, "binary": 0.5},
        "feature_names": list(names),
        "text_model": text_model.to_artifact(),
        "linear": parts["linear"].to_artifact(),
        "gbdt": vt.export_gbdt(parts["gbdt"], X_ref),
        "blend": {"w_linear": parts["w"], "platt_a": round(parts["a"], 10), "platt_b": round(parts["b"], 10)},
        "image_medians": v3t._split_medians(meds, vf.IMAGE_METRIC_KEYS),
        "album_medians": None,
        "student_cnn": {"median_logit": st["median"], "model": student_art},
        "vision_distill": {"student_distilled": True, "student": "micro_cnn_int8", "browser_neural_weights": True},
        "counterfactual_templates": dict(json.loads(json.dumps(vt.COUNTERFACTUAL_TEMPLATES)), rewrites=v3f.REWRITE_TEMPLATES),
        "counterfactual_labels": dict(vt.COUNTERFACTUAL_LABELS, **v3f.REWRITE_LABELS),
        "image_quality_tips": {
            "thresholds": dict(iq.QUALITY_TIP_THRESHOLDS),
            "tips": {k: t for k, t in iq.QUALITY_TIPS},
            "label": "Heuristic photo-quality checks",
        },
        "metadata": {
            "dataset_label": canonical,
            "n_samples": len(data.records),
            "n_distinct_rescuers": len(set(data.groups)),
            "n_splits": vt.N_SPLITS,
            "seed": v3t.SEED,
            "sklearn_version": sklearn.__version__,
            "numpy_version": np.__version__,
            "final_platt_used": parts["platt_used"],
            "ablation": {k: v for k, v in ablation["stages"].items()},
            "fold_auc": ablation["fold_metrics"],
            "group_overlap": ablation["group_overlap"],
            "cv_tree_counts": ablation["tree_counts"],
            "photo_stats": data.photos.public_stats(),
            "trainer_runs": dict(trainer.runs),
            "student_config": {k: v for k, v in trainer.cfg.items() if k != "trainer"},
        },
    }
    if v3t.VISION_COL in bundle["feature_names"]:
        raise mp.LeakageError("The browser artifact must never depend on the server teacher logit.")
    bundle["metadata"]["native_vs_export_max_abs_prob_diff"] = float(
        f"{native_vs_export_max_diff_v4(data, bundle, parts, oof_text, st['train']):.3e}"
    )
    log(f"Final v4 candidate: student {mc.student_bytes(student_art):,} B, bundle {bundle_bytes(bundle):,} B")
    return bundle, student_art


def native_vs_export_max_diff_v4(data: PreparedDataV4, bundle, parts, text_logits, student_vals, n_rows: int = 500) -> float:
    """Max |p_native - p_exported| where the exported path scores raw records like the browser."""
    names = bundle["feature_names"]
    rows = list(range(min(n_rows, len(data.records))))
    X = data.matrix(names, rows, np.asarray(text_logits)[rows], parts["img_medians"])
    X[:, names.index(STUDENT_COL)] = np.asarray(student_vals)[rows]
    p_native = vt.predict_full_stack(parts, X)
    worst = 0.0
    for k, i in enumerate(rows):
        rec = dict(data.records[i])
        rec[STUDENT_COL] = float(student_vals[i]) if data.has_cover[i] else None
        cov = data.photos.cover_metrics[i]
        if cov is not None:
            rec["image_quality"] = dict(cov)
        x_native = X[k]
        # Text logit must come from the exported text model, so compare on the
        # exported text logit: rebuild the native row with it.
        comp = score_components_v4(rec, bundle)
        x_exp = np.asarray(comp["x"], dtype=np.float64)
        x_nat = x_native.copy()
        x_nat[names.index(vf.TEXT_LOGIT_FEATURE)] = comp["text_logit"]
        p_nat = float(vt.predict_full_stack(parts, x_nat[None, :])[0])
        if not np.allclose(x_exp, x_nat, atol=1e-9):
            return float("inf")
        worst = max(worst, abs(p_nat - comp["probability"]))
    _ = p_native
    return worst


def bundle_bytes(bundle: Mapping[str, Any]) -> int:
    return len(vt.dump_artifact(bundle).encode("utf-8"))


# --------------------------------------------------------------------------
# Fail-closed promotion gate
# --------------------------------------------------------------------------


def promotion_gate(summary: Mapping[str, Any], *, threshold: float = V3_COVER_GROUP_AUC) -> Dict[str, Any]:
    """Every check must be present AND pass; anything missing or malformed rejects.

    `summary` keys: is_synthetic, data_source, rows_with_cover, teacher_present, group_overlap,
    group (v4_student GroupCV metrics), group_v3_cover (same-run paired
    baseline), student_bytes, bundle_bytes, parity, trainer_ok.
    """
    checks: List[Dict[str, Any]] = []

    def check(name: str, fn: Callable[[], bool], detail: str) -> None:
        try:
            ok = bool(fn())
        except Exception as exc:  # missing key / bad type -> fail closed
            ok, detail = False, f"{detail} (error: {type(exc).__name__})"
        checks.append({"check": name, "passed": ok, "detail": detail})

    def num(key: str, sub: Optional[str] = None) -> float:
        v = summary[key] if sub is None else summary[key][sub]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            raise TypeError(key)
        return float(v)

    check("real_kaggle_data", lambda: summary["is_synthetic"] is False and summary["data_source"] == "kaggle_historical_csv",
          "trained on the official historical Kaggle train.csv + train_images (never synthetic)")
    check("teacher_embeddings_present", lambda: summary["teacher_present"] is True,
          "student distilled from frozen MobileNetV3-Small embeddings (local weights, no downloads)")
    check("enough_real_covers", lambda: num("rows_with_cover") >= MIN_REAL_COVER_ROWS,
          f"at least {MIN_REAL_COVER_ROWS:,} listings with a decoded cover photo")
    check("zero_rescuer_overlap", lambda: num("group_overlap") == 0.0,
          "max shared RescuerIDs between any train and validation fold is 0")
    check("group_auc_strictly_above_v3_cover", lambda: num("group", "roc_auc") > threshold,
          f"v4_student GroupCV ROC-AUC strictly > {threshold:.4f} (deployed v3_cover)")
    check("beats_same_run_v3_cover", lambda: num("group", "roc_auc") > num("group_v3_cover", "roc_auc")
          and num("group", "brier_score") <= num("group_v3_cover", "brier_score")
          and num("group", "calibration_ece") <= num("group_v3_cover", "calibration_ece") + v3t.ECE_TOL,
          "paired same-fold comparison: AUC higher, Brier not worse, ECE within +0.002")
    check("student_under_200kb", lambda: 0 < num("student_bytes") < mc.MAX_STUDENT_BYTES, "int8 student JSON < 200,000 bytes")
    check("bundle_under_250kb", lambda: 0 < num("bundle_bytes") < MAX_BUNDLE_BYTES, "full v4 bundle < 250,000 bytes")
    check("export_parity", lambda: num("parity") <= PARITY_TOL, f"native vs exported max |dp| <= {PARITY_TOL:g}")
    check("trainer_ok", lambda: summary["trainer_ok"] is True, "student trainer finished (torch self-check or numpy reference)")
    promoted = bool(checks) and all(c["passed"] for c in checks)
    return {
        "promoted": promoted,
        "decision": "PROMOTE_V4_STUDENT" if promoted else "KEEP_V3_COVER",
        "threshold_group_auc": threshold,
        "checks": checks,
    }


def gate_summary(data: PreparedDataV4, ablation, bundle, student_art, is_synthetic: bool) -> Dict[str, Any]:
    g = ablation["stages"]["v4_student"].get("group")
    gc = ablation["stages"]["v3_cover"].get("group")
    return {
        "is_synthetic": bool(is_synthetic),
        "data_source": "synthetic_fixture" if is_synthetic else "kaggle_historical_csv",
        "rows_with_cover": int(data.has_cover.sum()),
        "teacher_present": data.photos.teacher is not None,
        "group_overlap": ablation["group_overlap"].get("max_shared_rescuers_between_train_and_val"),
        "group": g,
        "group_v3_cover": gc,
        "student_bytes": mc.student_bytes(student_art) if student_art else None,
        "bundle_bytes": bundle_bytes(bundle) if bundle else None,
        "parity": bundle["metadata"]["native_vs_export_max_abs_prob_diff"] if bundle else None,
        "trainer_ok": True,
    }


# --------------------------------------------------------------------------
# Report + outputs
# --------------------------------------------------------------------------


def _fmt(st: Optional[Mapping[str, Any]]) -> List[str]:
    if not st:
        return ["--"] * 4
    return [f"{st['roc_auc']:.4f}", f"{st['macro_f1']:.4f}", f"{st['brier_score']:.4f}", f"{st['calibration_ece']:.4f}"]


def format_v4_report(ablation, gate, summary, photo_stats, provenance: Sequence[str] = ()) -> str:
    lines = [
        "# v4 Micro-CNN Student Report (auto-generated by `src/v4_distill.py`)",
        "",
    ]
    if summary.get("is_synthetic"):
        lines += ["> **SYNTHETIC_VERIFICATION_ONLY** - offline pipeline check on synthetic data; NOT a competition result.", ""]
    lines += [f"- {p}" for p in provenance]
    lines += [
        f"- Photos decoded: {photo_stats}",
        f"- Max shared RescuerIDs between train and validation: {summary.get('group_overlap')}",
        f"- Student: {summary.get('student_bytes')} bytes int8 JSON; bundle {summary.get('bundle_bytes')} bytes; "
        f"native vs exported max |dp| {summary.get('parity')}",
        f"- Trainer runs: {ablation.get('trainer_runs')}",
        "",
        "| Stage | Scheme | ROC-AUC | Macro-F1 | Brier | ECE |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for s in ("v3_cover", "v4_student"):
        for scheme in ablation.get("schemes", ["group"]):
            lines.append(f"| {ablation['stages'][s]['label']} | {scheme} | " + " | ".join(_fmt(ablation["stages"][s].get(scheme))) + " |")
    lines += ["", f"Deployed reference: `v3_cover` GroupCV ROC-AUC {V3_COVER_GROUP_AUC:.4f}; "
              f"server-only teacher {TEACHER_GROUP_AUC:.4f}.", "", "## Fail-closed promotion gate", "",
              f"Decision: **{gate['decision']}**", "", "| Check | Passed | Rule |", "|---|---|---|"]
    for c in gate["checks"]:
        lines.append(f"| {c['check']} | {'yes' if c['passed'] else 'NO'} | {c['detail']} |")
    lines.append("")
    return "\n".join(lines)


def oof_predictions_csv(records: Sequence[Mapping[str, Any]], labels: Sequence[int], probs: Sequence[float]) -> str:
    """Per-PetID out-of-fold predictions as CSV text: exactly `PetID,y_true,y_prob`.

    PetID is the public Kaggle listing key; no RescuerID, name, description or any other
    column is written. Fails closed (ValueError) on a malformed or duplicate PetID, a
    non-0/1 label, or a non-finite / out-of-range probability.
    """
    if not (len(records) == len(labels) == len(probs)) or not records:
        raise ValueError("records, labels and probs must be non-empty and equal length")
    seen = set()
    lines = [",".join(OOF_CSV_COLUMNS)]
    for r, y, p in zip(records, labels, probs):
        pid = str(r.get("PetID") or "").strip()
        if not _PETID_RE.match(pid):
            raise ValueError("malformed PetID; refusing to export OOF predictions")
        if pid in seen:
            raise ValueError("duplicate PetID; refusing to export OOF predictions")
        seen.add(pid)
        if isinstance(y, bool) or y not in (0, 1):
            raise ValueError("labels must be 0 / 1")
        p = float(p)
        if not math.isfinite(p) or p < 0.0 or p > 1.0:
            raise ValueError("OOF probabilities must be finite and in [0, 1]")
        lines.append(f"{pid},{int(y)},{p:.10f}")
    return "\n".join(lines) + "\n"


def oof_source(ablation: Optional[Mapping[str, Any]]) -> Optional[Tuple[str, Sequence[float]]]:
    """The v4_student OOF used for the export: RescuerID GroupCV when present, else the first scheme."""
    oof = ((ablation or {}).get("oof") or {}).get("v4_student") or {}
    for scheme in ("group", *sorted(oof)):
        if scheme in oof:
            return scheme, oof[scheme]
    return None


def write_outputs(out_dir: Path, result: Mapping[str, Any]) -> Dict[str, Any]:
    """Always writes the gate JSON + report. Writes a deployable bundle ONLY when promoted."""
    from src import export_weights as ew

    out_dir = Path(out_dir)
    cand = out_dir / "v4_candidate"
    cand.mkdir(parents=True, exist_ok=True)
    gate = result["gate"]
    (cand / "v4_promotion_gate.json").write_text(json.dumps(gate, indent=2) + "\n", encoding="utf-8")
    (cand / "v4_cv_report.md").write_text(result["report"], encoding="utf-8")
    written = ["v4_candidate/v4_promotion_gate.json", "v4_candidate/v4_cv_report.md"]
    src_oof = oof_source(result.get("ablation"))
    data = result.get("data")
    if src_oof is not None and data is not None:
        # Written whatever the gate decides: the fairness audit needs it for either verdict.
        (cand / OOF_CSV_NAME).write_text(oof_predictions_csv(data.records, data.labels, src_oof[1]), encoding="utf-8")
        written.append(f"v4_candidate/{OOF_CSV_NAME}")
    if gate.get("promoted") is True and result.get("bundle") is not None:
        text = vt.dump_artifact(result["bundle"])
        if len(text.encode("utf-8")) >= MAX_BUNDLE_BYTES:
            raise ValueError("v4 bundle exceeds the 250 KB budget; refusing to export.")
        if (result["bundle"].get("metadata") or {}).get("v4_gate", {}).get("promoted") is not True:
            raise ValueError("v4 bundle does not record a passed promotion gate; refusing to export.")
        if ew.find_path_marker(text) is not None:
            raise ValueError("Path-like string found in v4 bundle; refusing to export.")
        web = out_dir / "web_data_v4"
        web.mkdir(parents=True, exist_ok=True)
        (web / "model_weights.json").write_text(text, encoding="utf-8")
        written.append("web_data_v4/model_weights.json")
    return {"written": written, "promoted": bool(gate.get("promoted"))}


def run_v4(
    records: Sequence[Mapping[str, Any]],
    photos: PhotoSet,
    *,
    is_synthetic: bool,
    cfg: Optional[Mapping[str, Any]] = None,
    schemes: Sequence[str] = ("group",),
    families: Sequence[str] = (),
    devices: Sequence[str] = (),
    log: Callable[..., None] = print,
) -> Dict[str, Any]:
    """Ablation -> candidate -> gate. Never raises past the gate: failures reject promotion."""
    require_ml_stack()
    mp.validate_schema(records, require_target=True)
    cfg = make_config(**(cfg or {}))
    trainer = StudentTrainer(cfg, devices=devices, log=log)
    data = PreparedDataV4(records, photos, strict_privacy=not is_synthetic)
    log(f"v4: {len(records)} rows, {photos.public_stats()}, trainer={trainer.backend()}, devices={trainer.devices}")
    ablation = bundle = student_art = None
    error = None
    try:
        ablation = run_ablation_v4(data, trainer, schemes=schemes, families=families, log=log)
        bundle, student_art = train_final_v4(data, trainer, ablation, is_synthetic=is_synthetic, families=families, log=log)
        summary = gate_summary(data, ablation, bundle, student_art, is_synthetic)
        summary["trainer_ok"] = trainer.runs["torch"] + trainer.runs["numpy"] > 0
    except Exception as exc:  # fail closed
        error = f"{type(exc).__name__}: {exc}"
        log(f"v4 pipeline error -> promotion rejected: {error}")
        summary = {"is_synthetic": bool(is_synthetic), "error": error}
    gate = promotion_gate(summary)

    def attach_gate() -> None:
        g = summary.get("group") or {}
        # The browser only enables the student when this block says promoted (fail-closed twice).
        bundle["metadata"]["v4_gate"] = {
            "promoted": bool(gate["promoted"]),
            "decision": gate["decision"],
            "group_auc": g.get("roc_auc"),
            "threshold_group_auc": V3_COVER_GROUP_AUC,
        }

    if bundle is not None and not error:
        # bundle_bytes must describe the FINAL serialized bundle, metadata.v4_gate included:
        # attach the verdict, re-measure, re-gate until the verdict is stable (fail closed if not).
        for _ in range(3):
            attach_gate()
            summary["bundle_bytes"] = bundle_bytes(bundle)
            regate = promotion_gate(summary)
            stable = regate["promoted"] == gate["promoted"]
            gate = regate
            if stable:
                break
        else:
            gate["promoted"], gate["decision"] = False, "KEEP_V3_COVER"
        attach_gate()
        summary["bundle_bytes"] = bundle_bytes(bundle)
    elif bundle is not None:
        attach_gate()
    if error:
        gate["error"] = error
    report = format_v4_report(ablation or {"stages": {s: {"label": l} for s, l in STAGE_LABELS_V4.items()}}, gate,
                              summary, photos.public_stats()) if ablation else (
        "# v4 Micro-CNN Student Report\n\nPipeline error; promotion rejected: " + str(error) + "\n")
    log(f"v4 promotion gate: {gate['decision']}")
    return {"ablation": ablation, "bundle": bundle, "student": student_art, "summary": summary, "gate": gate,
            "report": report, "data": data, "trainer_runs": dict(trainer.runs)}


# --------------------------------------------------------------------------
# Synthetic photos for offline verification (never presented as results)
# --------------------------------------------------------------------------


def synthetic_pet_photo(label: int, seed: int, size: Tuple[int, int] = (96, 80)):
    """A label-correlated synthetic RGB image (H, W, 3) uint8: brighter, centred blob for fast adopters."""
    rng = np.random.default_rng(seed)
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    cy, cx = h / 2 + rng.normal(0, h / 10), w / 2 + rng.normal(0, w / 10)
    r = min(h, w) * (0.35 if label == 0 else 0.18)
    blob = (((yy - cy) ** 2 + (xx - cx) ** 2) < r * r).astype(np.float64)
    base = rng.uniform(40, 90) if label == 1 else rng.uniform(90, 150)
    img = np.empty((h, w, 3))
    img[..., 0] = base + 90 * blob + rng.normal(0, 18, (h, w))
    img[..., 1] = base * 0.9 + 60 * blob + rng.normal(0, 18, (h, w))
    img[..., 2] = base * 0.8 + 30 * blob + rng.normal(0, 18, (h, w))
    return np.clip(img, 0, 255).astype(np.uint8)


def synthetic_photo_set(records: Sequence[Mapping[str, Any]], seed: int = 11, teacher_dim: int = 24, max_photos: int = 3) -> PhotoSet:
    """In-memory PhotoSet + mock teacher (random projection of pooled pixels). Photo Count gate honoured."""
    rng = np.random.default_rng(seed)
    proj = rng.normal(size=(8 * 8 * 3, teacher_dim))
    pixels, owner, slot, cover = [], [], [], [None] * len(records)
    for i, row in enumerate(records):
        n_photo = int(vf.strict_number(row.get("PhotoAmt")) or 0)
        if n_photo <= 0:
            continue
        label = mp.adoption_speed_to_urgency(row[mp.TARGET_COLUMN])
        for k in range(1, min(n_photo, max_photos) + 1):
            full = synthetic_pet_photo(label, seed * 100003 + i * 7 + k)
            pixels.append(mc.squash_area_rgb(full))
            owner.append(i)
            slot.append(k)
            if cover[i] is None:
                h, w = full.shape[:2]
                buf, tw, th = iq.area_downsample_rgb(full.tobytes(), w, h, iq.DOWNSAMPLE_MAX_DIM)
                cover[i] = v3f.sanitize_photo_metrics(iq.compute_quality_from_rgb(buf, tw, th, w, h))
    P = np.stack(pixels)
    pooled = P.reshape(len(P), 8, 8, 8, 8, 3).mean(axis=(2, 4)).reshape(len(P), -1) / 255.0
    teacher = np.tanh(pooled @ proj)
    return PhotoSet(len(records), P, owner, slot, teacher, cover, {"source": "synthetic_fixture"})


def write_synthetic_images(records: Sequence[Mapping[str, Any]], images_dir: Path, seed: int = 11, max_photos: int = 2) -> int:
    """Writes synthetic JPEGs `<PetID>-k.jpg` for an offline end-to-end extraction check."""
    from PIL import Image  # type: ignore

    images_dir = Path(images_dir)
    images_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    for i, row in enumerate(records):
        n_photo = int(vf.strict_number(row.get("PhotoAmt")) or 0)
        label = mp.adoption_speed_to_urgency(row[mp.TARGET_COLUMN])
        # Photo Count 0 rows still get a stray `-1.jpg`: extraction must ignore it.
        for k in range(1, max(1, min(n_photo, max_photos)) + 1):
            Image.fromarray(synthetic_pet_photo(label, seed * 100003 + i * 7 + k)).save(images_dir / f"{row['PetID']}-{k}.jpg", quality=92)
            n += 1
    return n


def mock_teacher_embed(dim: int = 24, seed: int = 5) -> Callable[[Any], Any]:
    """Deterministic stand-in for the frozen backbone on (N,3,224,224) inputs (offline tests only)."""
    rng = np.random.default_rng(seed)
    proj = rng.normal(size=(3 * 8 * 8, dim))

    def embed(batch):
        b = np.asarray(batch, dtype=np.float64)
        pooled = b.reshape(b.shape[0], 3, 8, 28, 8, 28).mean(axis=(3, 5)).reshape(b.shape[0], -1)
        return np.tanh(pooled @ proj / 8.0)

    return embed


def build_synthetic_fixture(out_path: Path, log: Callable[..., None] = lambda *_: None) -> Dict[str, Any]:
    """Synthetic v4 bundle for offline JS/DOM tests. Tagged SYNTHETIC; its gate is always rejected."""
    records = mp.generate_synthetic_dataset(n_samples=240, seed=42)
    res = run_v4(records, synthetic_photo_set(records), is_synthetic=True, cfg={"epochs": 2, "batch_size": 32}, log=log)
    bundle = res["bundle"]
    if bundle is None or res["gate"]["promoted"]:
        raise RuntimeError("synthetic fixture must build and must never be promoted")
    Path(out_path).write_text(vt.dump_artifact(bundle), encoding="utf-8")
    return bundle
