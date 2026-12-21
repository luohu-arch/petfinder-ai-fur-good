#!/usr/bin/env python3
"""v4 Micro-CNN student: a tiny depthwise-separable CNN on 64x64 cover photos.

Architecture (MobileNet-v1 style, no batch norm, ReLU after every conv)::

    64x64x3 --stem 3x3/2 conv (16)--> 32x32x16
            --dw 3x3/2 + pw (32)-->   16x16x32
            --dw 3x3/2 + pw (64)-->    8x8x64
            --dw 3x3/2 + pw (128)-->   4x4x128
            --global average pool-->   128-d embedding
            --linear--> 1 adoption-risk logit         (exported)
            --linear--> k teacher-PCA projections     (training only, never exported)

* Training: numpy forward + manual backward + Adam (float32), deterministic for a
  seed. The optional torch trainer in `src/v4_distill.py` mirrors this layout
  exactly and is converted back to the same parameter dict.
* Export: symmetric per-output-channel int8 weights (base64) + float scales and
  biases rounded to 9 significant digits. The shipped forward pass dequantizes
  `w = q * scale` in float64; `reference_forward` here and
  `web/micro_cnn.js` run the same arithmetic on the same 64x64 pixel buffer.
* Preprocessing: full-resolution decode, then an exact 64x64 integer box
  average ("squash", aspect ratio not preserved) with round-half-up, identical
  in Python (`squash_area_rgb`) and JS (`squashAreaRgb`).

Nothing here touches the network or any file system path; the module only
needs numpy (the exporter's base64/json parts are stdlib).
"""

from __future__ import annotations

import base64
import json
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    import numpy as np  # type: ignore

    NUMPY_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised under the system python
    NUMPY_AVAILABLE = False

SCHEMA = "micro_cnn_int8_v1"
INPUT_SIZE = 64
PIXEL_MEAN = 0.5
PIXEL_SCALE = 4.0  # x = (p / 255 - 0.5) * 4
STEM_CHANNELS = 16
STAGES: Tuple[Tuple[int, int], ...] = ((16, 32), (32, 64), (64, 128))
EMBED_DIM = STAGES[-1][1]
LOGIT_CLAMP = 20.0
MAX_STUDENT_BYTES = 200_000

# Layer table: (name, kind, cin, cout). kind: conv (3x3/2 dense), dw (3x3/2 depthwise), pw (1x1).
LAYERS: Tuple[Tuple[str, str, int, int], ...] = (("stem", "conv", 3, STEM_CHANNELS),) + tuple(
    item
    for k, (cin, cout) in enumerate(STAGES, start=1)
    for item in ((f"dw{k}", "dw", cin, cin), (f"pw{k}", "pw", cin, cout))
)


def param_shapes(proj_dim: int = 0) -> Dict[str, Tuple[int, ...]]:
    """Weight layouts: conv [3,3,cin,cout]; dw [9,c]; pw [cin,cout]; dense [in,out]."""
    shapes: Dict[str, Tuple[int, ...]] = {}
    for name, kind, cin, cout in LAYERS:
        if kind == "conv":
            shapes[f"{name}.w"] = (3, 3, cin, cout)
        elif kind == "dw":
            shapes[f"{name}.w"] = (9, cin)
        else:
            shapes[f"{name}.w"] = (cin, cout)
        shapes[f"{name}.b"] = (cout,)
    shapes["logit.w"] = (EMBED_DIM, 1)
    shapes["logit.b"] = (1,)
    if proj_dim > 0:
        shapes["proj.w"] = (EMBED_DIM, proj_dim)
        shapes["proj.b"] = (proj_dim,)
    return shapes


def count_params(include_proj: bool = False, proj_dim: int = 0) -> int:
    shapes = param_shapes(proj_dim if include_proj else 0)
    return sum(int(np.prod(s)) if NUMPY_AVAILABLE else math.prod(s) for s in shapes.values())


def macs_per_image() -> int:
    """Multiply-accumulates of one 64x64 forward pass (exported layers only)."""
    h = INPUT_SIZE
    total = 0
    for _name, kind, cin, cout in LAYERS:
        if kind in ("conv", "dw"):
            h = (h + 2 - 3) // 2 + 1
        total += h * h * (9 * cin * cout if kind == "conv" else 9 * cin if kind == "dw" else cin * cout)
    return total + EMBED_DIM


# --------------------------------------------------------------------------
# Preprocessing (Python <-> JS parity)
# --------------------------------------------------------------------------


def _box_bounds(o: int, size: int, out: int) -> Tuple[int, int]:
    a = (o * size) // out
    return a, max(a + 1, ((o + 1) * size) // out)


def squash_area_rgb_py(buf: Sequence[int], width: int, height: int, stride: int = 3, out: int = INPUT_SIZE) -> List[int]:
    """Pure-python reference of the exact out x out box average (RGB, round half up)."""
    w, h = int(width), int(height)
    if w <= 0 or h <= 0 or len(buf) < w * h * stride:
        raise ValueError("pixel buffer smaller than width*height*channels")
    res: List[int] = []
    for oy in range(out):
        y0, y1 = _box_bounds(oy, h, out)
        for ox in range(out):
            x0, x1 = _box_bounds(ox, w, out)
            sums = [0, 0, 0]
            for yy in range(y0, y1):
                base = yy * w
                for xx in range(x0, x1):
                    j = (base + xx) * stride
                    sums[0] += buf[j]
                    sums[1] += buf[j + 1]
                    sums[2] += buf[j + 2]
            cnt = (y1 - y0) * (x1 - x0)
            res.extend((2 * s + cnt) // (2 * cnt) for s in sums)
    return res


def squash_area_rgb(arr, out: int = INPUT_SIZE):
    """(H, W, >=3) uint8 array -> (out, out, 3) uint8, identical to `squash_area_rgb_py`."""
    a = np.asarray(arr)
    h, w = int(a.shape[0]), int(a.shape[1])
    if h < out or w < out:
        flat = a[:, :, :3].astype(np.int64).reshape(-1).tolist()
        return np.asarray(squash_area_rgb_py(flat, w, h, 3, out), dtype=np.uint8).reshape(out, out, 3)
    ys = np.asarray([(o * h) // out for o in range(out)], dtype=np.int64)
    xs = np.asarray([(o * w) // out for o in range(out)], dtype=np.int64)
    a64 = a[:, :, :3].astype(np.int64)
    rows = np.add.reduceat(a64, ys, axis=0)
    sums = np.add.reduceat(rows, xs, axis=1)
    cy = np.diff(np.append(ys, h))
    cx = np.diff(np.append(xs, w))
    cnt = (cy[:, None] * cx[None, :])[:, :, None]
    return ((2 * sums + cnt) // (2 * cnt)).astype(np.uint8)


def normalize_pixels(pixels_u8):
    """(..., 64, 64, 3) uint8 -> float input."""
    return (np.asarray(pixels_u8, dtype=np.float64) / 255.0 - PIXEL_MEAN) * PIXEL_SCALE


# --------------------------------------------------------------------------
# Layers (NHWC)
# --------------------------------------------------------------------------


def _pad(x):
    return np.pad(x, ((0, 0), (1, 1), (1, 1), (0, 0)))


def _out_size(h: int) -> int:
    return (h + 2 - 3) // 2 + 1


def _patches(xp, ho: int, wo: int):
    """List of 9 strided views (N, ho, wo, C) in (kh, kw) order."""
    return [xp[:, kh : kh + 2 * ho : 2, kw : kw + 2 * wo : 2, :] for kh in range(3) for kw in range(3)]


def conv3x3s2(x, w, b):
    n, h, wd, c = x.shape
    ho, wo = _out_size(h), _out_size(wd)
    cols = np.concatenate(_patches(_pad(x), ho, wo), axis=-1)  # (N,ho,wo,9C) order kh,kw,c
    out = cols.reshape(-1, 9 * c) @ w.reshape(9 * c, -1) + b
    return out.reshape(n, ho, wo, -1), cols


def dw3x3s2(x, w, b):
    n, h, wd, c = x.shape
    ho, wo = _out_size(h), _out_size(wd)
    pats = _patches(_pad(x), ho, wo)
    out = np.zeros((n, ho, wo, c), dtype=x.dtype)
    for k in range(9):
        out += pats[k] * w[k]
    return out + b, pats


def _col2im(dpats, shape):
    n, h, wd, c = shape
    ho, wo = _out_size(h), _out_size(wd)
    dxp = np.zeros((n, h + 2, wd + 2, c), dtype=dpats[0].dtype)
    k = 0
    for kh in range(3):
        for kw in range(3):
            dxp[:, kh : kh + 2 * ho : 2, kw : kw + 2 * wo : 2, :] += dpats[k]
            k += 1
    return dxp[:, 1:-1, 1:-1, :]


# --------------------------------------------------------------------------
# Parameters
# --------------------------------------------------------------------------


def init_params(proj_dim: int = 0, seed: int = 42, dtype="float32") -> Dict[str, Any]:
    """He-normal init (fan-in), zero biases."""
    rng = np.random.default_rng(seed)
    params: Dict[str, Any] = {}
    for key, shape in param_shapes(proj_dim).items():
        if key.endswith(".b"):
            params[key] = np.zeros(shape, dtype=dtype)
            continue
        if key.startswith("stem"):
            fan_in = 27
        elif key.startswith("dw"):
            fan_in = 9
        else:
            fan_in = shape[0]
        gain = 1.0 if key.startswith(("logit", "proj")) else 2.0
        params[key] = (rng.normal(size=shape) * math.sqrt(gain / fan_in)).astype(dtype)
    return params


# --------------------------------------------------------------------------
# Forward / backward
# --------------------------------------------------------------------------


def _quiet(fn):
    """numpy 2.0 + Accelerate can raise spurious matmul FP warnings; results are checked for finiteness."""

    def wrapped(*args, **kwargs):
        with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
            return fn(*args, **kwargs)

    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


@_quiet
def forward(params: Mapping[str, Any], x, keep_cache: bool = False):
    """x: (N,64,64,3) float. Returns (embedding (N,128), logit (N,), proj (N,k) or None, cache)."""
    cache: List[Tuple[Any, ...]] = []
    h = x
    for name, kind, _cin, _cout in LAYERS:
        w, b = params[f"{name}.w"], params[f"{name}.b"]
        if kind == "conv":
            z, aux = conv3x3s2(h, w, b)
        elif kind == "dw":
            z, aux = dw3x3s2(h, w, b)
        else:
            aux = h
            z = h @ w + b
        a = np.maximum(z, 0)
        if keep_cache:
            cache.append((name, kind, h.shape, aux, z > 0))
        h = a
    n, hh, ww, c = h.shape
    emb = h.reshape(n, hh * ww, c).mean(axis=1)
    logit = (emb @ params["logit.w"] + params["logit.b"])[:, 0]
    proj = emb @ params["proj.w"] + params["proj.b"] if "proj.w" in params else None
    return emb, logit, proj, (cache, h.shape) if keep_cache else None


@_quiet
def backward(params: Mapping[str, Any], cache, emb, dlogit, dproj=None) -> Dict[str, Any]:
    """Gradients for every parameter given dL/dlogit (N,) and optional dL/dproj (N,k)."""
    layer_cache, last_shape = cache
    grads: Dict[str, Any] = {}
    demb = dlogit[:, None] @ params["logit.w"].T
    grads["logit.w"] = emb.T @ dlogit[:, None]
    grads["logit.b"] = np.asarray([dlogit.sum()], dtype=emb.dtype)
    if dproj is not None:
        grads["proj.w"] = emb.T @ dproj
        grads["proj.b"] = dproj.sum(axis=0)
        demb = demb + dproj @ params["proj.w"].T
    n, hh, ww, c = last_shape
    dh = np.broadcast_to((demb / (hh * ww))[:, None, None, :], last_shape).astype(emb.dtype)
    for name, kind, in_shape, aux, mask in reversed(layer_cache):
        dz = dh * mask
        if kind == "pw":
            cin = in_shape[-1]
            grads[f"{name}.w"] = aux.reshape(-1, cin).T @ dz.reshape(-1, dz.shape[-1])
            grads[f"{name}.b"] = dz.sum(axis=(0, 1, 2))
            dh = dz @ params[f"{name}.w"].T
        elif kind == "dw":
            w = params[f"{name}.w"]
            grads[f"{name}.w"] = np.stack([(aux[k] * dz).sum(axis=(0, 1, 2)) for k in range(9)])
            grads[f"{name}.b"] = dz.sum(axis=(0, 1, 2))
            dh = _col2im([dz * w[k] for k in range(9)], in_shape)
        else:  # stem: input gradient not needed
            cin = in_shape[-1]
            grads[f"{name}.w"] = (aux.reshape(-1, 9 * cin).T @ dz.reshape(-1, dz.shape[-1])).reshape(3, 3, cin, -1)
            grads[f"{name}.b"] = dz.sum(axis=(0, 1, 2))
    return grads


def loss_and_grads(params, x, y, t=None, sample_weight=None, proj_weight: float = 1.0):
    """BCE(logit, y) + proj_weight * mean-squared error(proj, t) with gradients."""
    emb, logit, proj, cache = forward(params, x, keep_cache=True)
    n = x.shape[0]
    sw = np.ones(n, dtype=x.dtype) if sample_weight is None else np.asarray(sample_weight, dtype=x.dtype)
    denom = max(float(sw.sum()), 1e-12)
    z = np.clip(logit, -40, 40)
    p = 1.0 / (1.0 + np.exp(-z))
    bce = float(np.sum(sw * (np.logaddexp(0, z) - y * z)) / denom)
    dlogit = (sw * (p - y) / denom).astype(x.dtype)
    loss = bce
    dproj = None
    if t is not None and proj is not None and proj_weight > 0:
        k = proj.shape[1]
        diff = proj - t
        loss += proj_weight * float(np.sum(sw[:, None] * diff * diff) / (denom * k))
        dproj = (proj_weight * 2.0 * sw[:, None] * diff / (denom * k)).astype(x.dtype)
    grads = backward(params, cache, emb, dlogit, dproj)
    return loss, bce, grads


class Adam:
    def __init__(self, params: Mapping[str, Any], lr: float = 2e-3, b1: float = 0.9, b2: float = 0.999,
                 eps: float = 1e-8, weight_decay: float = 1e-4) -> None:
        self.lr, self.b1, self.b2, self.eps, self.wd = lr, b1, b2, eps, weight_decay
        self.m = {k: np.zeros_like(v) for k, v in params.items()}
        self.v = {k: np.zeros_like(v) for k, v in params.items()}
        self.t = 0

    def step(self, params: Dict[str, Any], grads: Mapping[str, Any]) -> None:
        self.t += 1
        c1 = 1.0 - self.b1 ** self.t
        c2 = 1.0 - self.b2 ** self.t
        for k, g in grads.items():
            if self.wd and k.endswith(".w"):
                g = g + self.wd * params[k]
            self.m[k] = self.b1 * self.m[k] + (1 - self.b1) * g
            self.v[k] = self.b2 * self.v[k] + (1 - self.b2) * g * g
            params[k] = (params[k] - self.lr * (self.m[k] / c1) / (np.sqrt(self.v[k] / c2) + self.eps)).astype(params[k].dtype)


TRAIN_DEFAULTS = {"epochs": 8, "batch_size": 64, "lr": 2e-3, "proj_weight": 1.0, "weight_decay": 1e-4, "flip": True}


def train_student_numpy(
    pixels_u8,
    labels,
    targets=None,
    *,
    epochs: int = TRAIN_DEFAULTS["epochs"],
    batch_size: int = TRAIN_DEFAULTS["batch_size"],
    lr: float = TRAIN_DEFAULTS["lr"],
    proj_weight: float = TRAIN_DEFAULTS["proj_weight"],
    weight_decay: float = TRAIN_DEFAULTS["weight_decay"],
    flip: bool = TRAIN_DEFAULTS["flip"],
    seed: int = 42,
    log=None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Trains the student on (N,64,64,3) uint8 photos. Returns (float32 params, history)."""
    X = np.asarray(pixels_u8, dtype=np.uint8)
    y = np.asarray(labels, dtype=np.float32)
    T = None if targets is None else np.asarray(targets, dtype=np.float32)
    k = 0 if T is None else T.shape[1]
    params = init_params(k, seed=seed)
    opt = Adam(params, lr=lr, weight_decay=weight_decay)
    rng = np.random.default_rng(seed + 1)
    n = X.shape[0]
    pos = float(y.mean()) if n else 0.5
    if 0.0 < pos < 1.0:
        params["logit.b"][:] = math.log(pos / (1.0 - pos))
    hist: Dict[str, Any] = {"loss": [], "bce": [], "backend": "numpy"}
    for ep in range(int(epochs)):
        if ep == max(1, (2 * int(epochs)) // 3):
            opt.lr = lr * 0.3
        order = rng.permutation(n)
        tot = tot_bce = 0.0
        for s in range(0, n, batch_size):
            idx = order[s : s + batch_size]
            xb = normalize_pixels(X[idx]).astype(np.float32)
            if flip:
                f = rng.random(len(idx)) < 0.5
                xb[f] = xb[f, :, ::-1, :]
            tb = None if T is None else T[idx]
            loss, bce, grads = loss_and_grads(params, xb, y[idx], tb, proj_weight=proj_weight)
            if not math.isfinite(loss):
                raise FloatingPointError("non-finite micro-cnn training loss")
            opt.step(params, grads)
            tot += loss * len(idx)
            tot_bce += bce * len(idx)
        hist["loss"].append(tot / max(1, n))
        hist["bce"].append(tot_bce / max(1, n))
        if log:
            log(f"    micro-cnn epoch {ep + 1}/{epochs}: loss={hist['loss'][-1]:.4f} bce={hist['bce'][-1]:.4f}")
    return params, hist


def predict_logits_float(params: Mapping[str, Any], pixels_u8, batch_size: int = 512):
    out = []
    for s in range(0, len(pixels_u8), batch_size):
        _e, z, _p, _c = forward(params, normalize_pixels(pixels_u8[s : s + batch_size]))
        out.append(z)
    return np.concatenate(out) if out else np.zeros(0)


# --------------------------------------------------------------------------
# int8 export + float64 reference forward (what the browser runs)
# --------------------------------------------------------------------------


def _round9(v: float) -> float:
    return float(f"{float(v):.9g}")


def quantize_per_channel(w) -> Tuple[Any, List[float]]:
    """Symmetric int8 per output channel (last axis). Returns (int8 array, scales)."""
    w = np.asarray(w, dtype=np.float64)
    flat = w.reshape(-1, w.shape[-1])
    amax = np.abs(flat).max(axis=0)
    scales = [_round9(a / 127.0) if a > 0 else 1.0 for a in amax]
    s = np.asarray(scales, dtype=np.float64)
    q = np.clip(np.rint(flat / s), -127, 127).astype(np.int8)
    return q.reshape(w.shape), scales


def export_student(params: Mapping[str, Any], *, meta: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """Compact JSON-safe int8 artifact (only the exported layers; never the PCA projection head)."""
    layers = []
    for name, kind, cin, cout in LAYERS + (("logit", "dense", EMBED_DIM, 1),):
        q, scales = quantize_per_channel(params[f"{name}.w"])
        layers.append(
            {
                "name": name,
                "kind": kind,
                "cin": cin,
                "cout": cout,
                "shape": list(q.shape),
                "q": base64.b64encode(q.astype(np.int8).tobytes(order="C")).decode("ascii"),
                "scale": scales,
                "bias": [_round9(b) for b in np.asarray(params[f"{name}.b"], dtype=np.float64).ravel()],
            }
        )
    art: Dict[str, Any] = {
        "schema": SCHEMA,
        "input": {"size": INPUT_SIZE, "channels": "rgb", "resize": "squash_area_box_round_half_up",
                  "mean": PIXEL_MEAN, "scale": PIXEL_SCALE},
        "activation": "relu",
        "padding": 1,
        "stride": 2,
        "embed_dim": EMBED_DIM,
        "logit_clamp": LOGIT_CLAMP,
        "layers": layers,
    }
    if meta:
        art["meta"] = dict(meta)
    return art


def student_bytes(art: Mapping[str, Any]) -> int:
    return len(json.dumps(art, separators=(",", ":"), sort_keys=True).encode("utf-8"))


def dequantize(art: Mapping[str, Any]) -> Dict[str, Any]:
    """Float64 parameter dict from an exported artifact (validates shapes and int8 payloads)."""
    if art.get("schema") != SCHEMA:
        raise ValueError("unknown micro-cnn schema")
    params: Dict[str, Any] = {}
    expected = param_shapes(0)
    for layer in art["layers"]:
        name = layer["name"]
        shape = tuple(int(s) for s in layer["shape"])
        if expected.get(f"{name}.w") != shape:
            raise ValueError(f"bad shape for {name}")
        q = np.frombuffer(base64.b64decode(layer["q"]), dtype=np.int8)
        if q.size != int(np.prod(shape)):
            raise ValueError(f"bad payload length for {name}")
        scale = np.asarray(layer["scale"], dtype=np.float64)
        bias = np.asarray(layer["bias"], dtype=np.float64)
        if scale.size != shape[-1] or bias.size != shape[-1]:
            raise ValueError(f"bad scale/bias length for {name}")
        flat = q.astype(np.float64).reshape(-1, shape[-1]) * scale
        params[f"{name}.w"] = flat.reshape(shape)
        params[f"{name}.b"] = bias
    if set(params) != set(expected):
        raise ValueError("micro-cnn artifact is missing layers")
    return params


def reference_forward(art_or_params, pixels_u8) -> Tuple[Any, Any]:
    """Float64 forward of the SHIPPED (dequantized int8) model: (embeddings, clamped logits)."""
    params = dequantize(art_or_params) if "layers" in art_or_params else art_or_params
    px = np.asarray(pixels_u8, dtype=np.uint8)
    single = px.ndim == 3
    if single:
        px = px[None]
    emb, z, _p, _c = forward(params, normalize_pixels(px))
    z = np.clip(z, -LOGIT_CLAMP, LOGIT_CLAMP)
    return (emb[0], z[0]) if single else (emb, z)
