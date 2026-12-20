#!/usr/bin/env python3
"""Optional frozen pretrained vision teacher for offline distillation (v3).

* Backbones: torchvision `MobileNetV3-Small` (default) or `EfficientNet-B0`
  (torchvision, or timm as a fallback), built with `weights=None` and filled
  ONLY from a local weights file (`--vision-weights <path>`, or auto-detected
  under an attached Kaggle input directory). There are no runtime downloads:
  no `pretrained=True`, no hub calls, and offline flags are set for HF/timm.
* Per pet, photos `<PetID>-1.jpg` .. `-5.jpg` are embedded by the frozen
  backbone (global average pool), each embedding is L2-normalized, and the
  album is pooled as [mean, max] (attention-free).
* The teacher head (`StandardScaler -> PCA(16-32) -> LogisticRegression`) is
  fit strictly inside each training fold; training-fold logits come from an
  inner RescuerID-grouped K-fold, so `vision_teacher_logit` is out-of-fold.
* Fail-safe: missing torch / torchvision / weights / train_images, or
  `--vision-backbone none`, returns `enabled=False` with the reasons and the
  pipeline continues CSV/photo-quality only. Nothing here touches the network.

The browser never sees any of this: the deployable student (GBDT + logistic)
is trained on soft targets from the teacher and keeps only its own weights.
PetID is used only as a file key and never stored in any output.
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_COMP_DIR = Path(__file__).resolve().parent.parent
if str(_COMP_DIR) not in sys.path:
    sys.path.insert(0, str(_COMP_DIR))

from src import v2_features as vf  # noqa: E402  (stdlib-only strict_number)

try:  # numpy / scikit-learn are needed for the teacher head only
    import numpy as np  # type: ignore
    from sklearn.decomposition import PCA  # type: ignore
    from sklearn.linear_model import LogisticRegression  # type: ignore
    from sklearn.preprocessing import StandardScaler  # type: ignore

    HEAD_STACK_AVAILABLE = True
except ImportError:  # pragma: no cover
    HEAD_STACK_AVAILABLE = False

SUPPORTED_BACKBONES: Tuple[str, ...] = ("mobilenet_v3_small", "efficientnet_b0")
DEFAULT_BACKBONE = "mobilenet_v3_small"
TIMM_NAMES = {"mobilenet_v3_small": "mobilenetv3_small_100", "efficientnet_b0": "efficientnet_b0"}
EMBED_DIMS = {"mobilenet_v3_small": 576, "efficientnet_b0": 1280}
WEIGHT_SUFFIXES = (".pth", ".pt", ".bin")
IMAGE_SIZE = 224
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)
MAX_PHOTOS = 5
HEAD_PCA_DIM = 24
HEAD_C = 0.5
DISTILL_ALPHA = 0.5  # soft target = (1 - alpha) * y + alpha * p_teacher (fixed, not tuned on CV)
SEED = 42

OFFLINE_ENV = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "TIMM_OFFLINE": "1"}


def _set_offline_env() -> None:
    for k, v in OFFLINE_ENV.items():
        os.environ.setdefault(k, v)


def find_local_weights(backbone: str, roots: Sequence[Path]) -> Optional[Path]:
    """First local weights file whose name mentions the backbone (no network)."""
    keys = {
        "mobilenet_v3_small": ("mobilenet_v3_small", "mobilenetv3_small", "mobilenet-v3-small"),
        "efficientnet_b0": ("efficientnet_b0", "efficientnet-b0", "efficientnetb0", "tf_efficientnet_b0"),
    }.get(backbone, (backbone,))
    for root in roots:
        try:
            if not Path(root).is_dir():
                continue
            for path in sorted(Path(root).rglob("*")):
                name = path.name.lower()
                if path.is_file() and name.endswith(WEIGHT_SUFFIXES) and any(k in name for k in keys):
                    return path
        except OSError:
            continue
    return None


COMPETITION_INPUT_NAME = "petfinder-adoption-prediction"


def vision_search_roots(input_root: Path, competition_name: str = COMPETITION_INPUT_NAME) -> List[Path]:
    """Attached input dirs to scan for weights, never the competition data.

    Excludes both `<input_root>/<competition_name>` and the nested Kaggle mount
    `<input_root>/competitions/<competition_name>` (the 58k-photo folder);
    other children of `competitions/` are kept.
    """
    root = Path(input_root)
    if not root.is_dir():
        return []
    out: List[Path] = []
    for p in sorted(root.iterdir()):
        if not p.is_dir() or p.name == competition_name:
            continue
        if p.name == "competitions":
            out.extend(c for c in sorted(p.iterdir()) if c.is_dir() and c.name != competition_name)
            continue
        out.append(p)
    return out


def probe_vision_stack(
    backbone: str = DEFAULT_BACKBONE,
    weights_path: Optional[Path] = None,
    images_dir: Optional[Path] = None,
    search_roots: Sequence[Path] = (),
    require_gpu: bool = False,
) -> Dict[str, Any]:
    """Decides whether vision distillation can run here. Never raises, never downloads."""
    status: Dict[str, Any] = {
        "vision_distill_enabled": False,
        "backbone": backbone,
        "torch_available": False,
        "torchvision_available": False,
        "timm_available": False,
        "cuda_available": False,
        "weights_found": False,
        "images_found": images_dir is not None and Path(images_dir).is_dir(),
        "reasons": [],
    }
    reasons: List[str] = status["reasons"]
    if backbone in ("", "none", None):
        reasons.append("vision backbone disabled (--vision-backbone none)")
        status["backbone"] = "none"
        return status
    if backbone not in SUPPORTED_BACKBONES:
        reasons.append(f"unsupported backbone {backbone!r}")
        return status
    try:
        import torch  # type: ignore  # noqa: F401

        status["torch_available"] = True
        status["cuda_available"] = bool(torch.cuda.is_available())
    except Exception:
        reasons.append("torch not installed")
    for mod in ("torchvision", "timm"):
        try:
            __import__(mod)
            status[f"{mod}_available"] = True
        except Exception:
            pass
    if status["torch_available"] and not (status["torchvision_available"] or status["timm_available"]):
        reasons.append("neither torchvision nor timm installed")
    path = Path(weights_path) if weights_path else find_local_weights(backbone, search_roots)
    if path is not None and Path(path).is_file():
        status["weights_found"] = True
        status["weights_file"] = Path(path).name  # file name only, never a path
        status["_weights_path"] = Path(path)
    else:
        reasons.append("no local backbone weights file (attach one; nothing is downloaded)")
    if not status["images_found"]:
        reasons.append("train_images/ not present")
    if require_gpu and not status["cuda_available"]:
        reasons.append("GPU required but CUDA unavailable")
    status["vision_distill_enabled"] = not reasons
    return status


def public_status(status: Dict[str, Any]) -> Dict[str, Any]:
    """Status without private keys (safe to print / store in an artifact)."""
    return {k: v for k, v in status.items() if not k.startswith("_")}


# --------------------------------------------------------------------------
# Embedding extraction (torch path; exercised on Kaggle with attached weights)
# --------------------------------------------------------------------------


def _load_state_dict(torch_mod, path: Path):
    try:
        state = torch_mod.load(str(path), map_location="cpu", weights_only=True)
    except TypeError:  # older torch without weights_only
        state = torch_mod.load(str(path), map_location="cpu")
    if isinstance(state, dict) and "state_dict" in state and isinstance(state["state_dict"], dict):
        state = state["state_dict"]
    if isinstance(state, dict) and "model" in state and isinstance(state["model"], dict):
        state = state["model"]
    return {str(k)[7:] if str(k).startswith("module.") else str(k): v for k, v in state.items()}


def build_frozen_backbone(backbone: str, weights_path: Path, device: str = "cpu"):
    """Frozen feature extractor from LOCAL weights only (returns callable on NCHW float tensors)."""
    _set_offline_env()
    import torch  # type: ignore

    state = _load_state_dict(torch, Path(weights_path))
    model = None
    try:
        import torchvision  # type: ignore

        ctor = getattr(torchvision.models, backbone)
        model = ctor(weights=None)
        missing, _unexpected = model.load_state_dict(state, strict=False)
        if any(not k.startswith("classifier") for k in missing):
            model = None  # not torchvision-format weights; try timm below
        else:
            feats = model.features
            pool = torch.nn.AdaptiveAvgPool2d(1)

            def forward(x):
                return torch.flatten(pool(feats(x)), 1)

    except Exception:
        model = None
    if model is None:
        import timm  # type: ignore

        model = timm.create_model(TIMM_NAMES.get(backbone, backbone), pretrained=False, num_classes=0)
        missing, _unexpected = model.load_state_dict(state, strict=False)
        if any(not (k.startswith("classifier") or k.startswith("head") or k.startswith("fc")) for k in missing):
            raise ValueError("Weights file does not match the requested backbone.")

        def forward(x):
            return model(x)

    model.eval().to(device)
    for p in model.parameters():
        p.requires_grad_(False)

    def embed(batch_nchw):
        with torch.no_grad():
            t = torch.as_tensor(batch_nchw, dtype=torch.float32, device=device)
            return forward(t).float().cpu().numpy()

    return embed


def preprocess_image(path: Path, size: int = IMAGE_SIZE):
    """EXIF-aware decode -> RGB -> bilinear resize to size x size -> ImageNet-normalized CHW float32."""
    from PIL import Image, ImageOps  # type: ignore

    with Image.open(path) as img:
        rgb = ImageOps.exif_transpose(img).convert("RGB").resize((size, size), Image.BILINEAR)
        arr = np.asarray(rgb, dtype=np.float32) / 255.0
    arr = (arr - np.asarray(IMAGENET_MEAN, dtype=np.float32)) / np.asarray(IMAGENET_STD, dtype=np.float32)
    return np.transpose(arr, (2, 0, 1))


def l2_normalize_rows(E):
    norms = np.linalg.norm(E, axis=1, keepdims=True)
    return E / np.where(norms > 1e-12, norms, 1.0)


def pool_album(embeddings) -> "np.ndarray":
    """[mean, max] of L2-normalized per-photo embeddings (attention-free)."""
    E = l2_normalize_rows(np.asarray(embeddings, dtype=np.float64))
    return np.concatenate([E.mean(axis=0), E.max(axis=0)])


def extract_pet_embeddings(
    records: Sequence[Dict[str, Any]],
    images_dir: Path,
    embed_fn: Callable[[Any], Any],
    max_photos: int = MAX_PHOTOS,
    batch_size: int = 64,
    preprocess: Callable[[Path], Any] = preprocess_image,
    log: Callable[[str], None] = lambda *_: None,
):
    """Pooled album embeddings (n_rows, 2*D) + has-photo mask. PetID is a file key only."""
    jobs: List[Tuple[int, Path]] = []
    cap = max(1, min(int(max_photos), MAX_PHOTOS))
    for i, row in enumerate(records):
        # Photo Count gate (same as PreparedDataV3.photo_pos): PhotoAmt missing
        # or <= 0 never embeds a stray `<PetID>-1.jpg`; the row stays masked and
        # routes to the teacher head's no_photo_logit.
        if (vf.strict_number(row.get("PhotoAmt")) or 0.0) <= 0.0:
            continue
        pet_id = str(row.get("PetID") or "").strip()
        if not pet_id:
            continue
        for k in range(1, cap + 1):
            path = Path(images_dir) / f"{pet_id}-{k}.jpg"
            if path.exists():
                jobs.append((i, path))
    per_row: Dict[int, List[Any]] = {}
    batch: List[Any] = []
    owners: List[int] = []
    n_failed = 0

    def flush() -> None:
        if not batch:
            return
        out = np.asarray(embed_fn(np.stack(batch)), dtype=np.float64)
        for owner, vec in zip(owners, out):
            per_row.setdefault(owner, []).append(vec)
        batch.clear()
        owners.clear()

    for j, (i, path) in enumerate(jobs):
        try:
            batch.append(preprocess(path))
            owners.append(i)
        except Exception:
            n_failed += 1
        if len(batch) >= batch_size:
            flush()
        if j and j % 5000 == 0:
            log(f"  embedded {j}/{len(jobs)} photos")
    flush()
    if not per_row:
        return None, np.zeros(len(records), dtype=bool), {"photos": 0, "failed": n_failed, "rows": 0}
    dim = len(next(iter(per_row.values()))[0])
    E = np.zeros((len(records), 2 * dim), dtype=np.float64)
    mask = np.zeros(len(records), dtype=bool)
    for i, vecs in per_row.items():
        E[i] = pool_album(vecs)
        mask[i] = True
    return E, mask, {"photos": sum(len(v) for v in per_row.values()), "failed": n_failed, "rows": int(mask.sum())}


# --------------------------------------------------------------------------
# Fold-local teacher head
# --------------------------------------------------------------------------


class VisionTeacherHead:
    """StandardScaler -> PCA(k) -> LogisticRegression on pooled embeddings (fit per fold)."""

    def __init__(self, n_components: int = HEAD_PCA_DIM, C: float = HEAD_C) -> None:
        self.n_components = n_components
        self.C = C

    def fit(self, E, mask, y) -> "VisionTeacherHead":
        y = np.asarray(y, dtype=np.int64)
        mask = np.asarray(mask, dtype=bool)
        no_photo = y[~mask]
        rate = float(no_photo.mean()) if no_photo.size else float(y.mean()) if y.size else 0.5
        rate = min(max(rate, 1e-4), 1 - 1e-4)
        self.no_photo_logit = math.log(rate / (1 - rate))
        self.fitted = False
        rows = np.nonzero(mask)[0]
        if rows.size < 10 or len(set(y[rows].tolist())) < 2:
            return self
        X = np.asarray(E, dtype=np.float64)[rows]
        self.scaler = StandardScaler().fit(X)
        k = int(max(1, min(self.n_components, X.shape[1], rows.size - 1)))
        self.pca = PCA(n_components=k, random_state=SEED).fit(self.scaler.transform(X))
        Z = self.pca.transform(self.scaler.transform(X))
        self.clf = LogisticRegression(C=self.C, solver="lbfgs", max_iter=2000, random_state=SEED).fit(Z, y[rows])
        self.fitted = True
        return self

    def decision_function(self, E, mask):
        mask = np.asarray(mask, dtype=bool)
        out = np.full(len(mask), self.no_photo_logit, dtype=np.float64)
        rows = np.nonzero(mask)[0]
        if self.fitted and rows.size:
            Z = self.pca.transform(self.scaler.transform(np.asarray(E, dtype=np.float64)[rows]))
            out[rows] = self.clf.decision_function(Z)
        if not np.all(np.isfinite(out)):
            raise FloatingPointError("Non-finite vision teacher logits")
        return out


def teacher_logits_for_fold(E, mask, labels, train_idx, val_idx, inner_folds, assert_disjoint=None):
    """OOF teacher logits for train rows (inner folds) + full-train-fold logits for val rows.

    `inner_folds` are (tr, va) index lists inside train_idx (RescuerID-grouped
    for GroupCV). `assert_disjoint(tr, va)` is called on every inner split.
    The val rows are never used by any head that scores them.
    """
    y = np.asarray(labels, dtype=np.int64)
    oof = np.zeros(len(labels), dtype=np.float64)
    for tr, va in inner_folds:
        if assert_disjoint is not None:
            assert_disjoint(tr, va)
        tr_a, va_a = np.asarray(tr, dtype=np.int64), np.asarray(va, dtype=np.int64)
        head = VisionTeacherHead().fit(E[tr_a], mask[tr_a], y[tr_a])
        oof[va_a] = head.decision_function(E[va_a], mask[va_a])
    tr_all, va_all = np.asarray(train_idx, dtype=np.int64), np.asarray(val_idx, dtype=np.int64)
    head = VisionTeacherHead().fit(E[tr_all], mask[tr_all], y[tr_all])
    return oof[tr_all], head.decision_function(E[va_all], mask[va_all]), head


def mock_embeddings(labels, n_dim: int = 32, signal: float = 0.8, seed: int = 7, photo_mask=None):
    """Synthetic label-correlated embeddings for offline tests (never real vision numbers)."""
    rng = np.random.default_rng(seed)
    y = np.asarray(labels, dtype=np.float64)
    E = rng.normal(size=(len(y), n_dim))
    E[:, 0] += signal * (2 * y - 1)
    E[:, 1] -= 0.5 * signal * (2 * y - 1)
    mask = np.ones(len(y), dtype=bool) if photo_mask is None else np.asarray(photo_mask, dtype=bool)
    E[~mask] = 0.0
    return E, mask
