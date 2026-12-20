#!/usr/bin/env python3
"""Millisecond, privacy-safe photo-quality signals (Pillow <-> HTML5 Canvas parity).

Pipeline (identical in Python and `web/fur_good_v2.js`):
  1. decode at full resolution with EXIF orientation applied
     (Pillow `ImageOps.exif_transpose`; browsers apply EXIF when drawing),
  2. `area_downsample_rgb`: deterministic integer box-average to <= 64 px
     (round-half-up integer arithmetic, so both languages produce the same bytes),
  3. `compute_quality_from_rgb`: pure float math on that buffer.
Tests assert `max_abs_diff < 1e-6` for steps 2-3 on identical decoded pixels.
Different JPEG decoders may still differ by small rounding in step 1.

Signals (all in [0, 1]):
  img_res_adequacy     shorter original side vs 120..600 px
  img_aspect_balance   1 - |ln(W/H)| / ln(3)
  img_luminance        mean Rec.601 luma
  img_exposure         1 - |luma - 0.5| / 0.5
  img_contrast         2 * luma standard deviation (clipped)
  img_dynamic_range    luma p95 - p5
  img_sharpness        L / (L + 0.15), L = mean |4-neighbour Laplacian| (never saturates)
  img_edge_density     S / (S + 0.5),  S = mean Sobel magnitude (never saturates)
  img_center_vibrancy  Hasler-Suesstrunk colourfulness of the centre crop / 150
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

DOWNSAMPLE_MAX_DIM = 64
SHARPNESS_HALF = 0.15
EDGE_HALF = 0.5


def target_size(width: int, height: int, max_dim: int = DOWNSAMPLE_MAX_DIM) -> Tuple[int, int]:
    """Output size for area downsampling (floor(x + 0.5) rounding, never upsamples)."""
    w = int(width)
    h = int(height)
    longest = max(w, h)
    if longest <= max_dim:
        return w, h
    tw = max(1, min(w, int(math.floor(w * max_dim / longest + 0.5))))
    th = max(1, min(h, int(math.floor(h * max_dim / longest + 0.5))))
    return tw, th


def area_downsample_rgb(
    rgb: Sequence[int], width: int, height: int, max_dim: int = DOWNSAMPLE_MAX_DIM
) -> Tuple[List[int], int, int]:
    """Deterministic integer box-average downsample of a row-major RGB buffer.

    Output pixel (ox, oy) averages source columns [ox*W//tw, (ox+1)*W//tw) and rows
    [oy*H//th, (oy+1)*H//th), rounded half-up with exact integer arithmetic.
    Mirrored by `areaDownsampleRgb` in web/fur_good_v2.js.
    """
    w = int(width)
    h = int(height)
    tw, th = target_size(w, h, max_dim)
    if len(rgb) < w * h * 3:
        raise ValueError("RGB buffer smaller than width*height*3")
    xs = [((ox * w) // tw, ((ox + 1) * w) // tw) for ox in range(tw)]
    ys = [((oy * h) // th, ((oy + 1) * h) // th) for oy in range(th)]
    try:
        import numpy as _np  # type: ignore

        arr = _np.frombuffer(bytes(rgb[: w * h * 3]), dtype=_np.uint8).reshape(h, w, 3).astype(_np.int64)
        integral = _np.zeros((h + 1, w + 1, 3), dtype=_np.int64)
        integral[1:, 1:] = arr.cumsum(axis=0).cumsum(axis=1)
        out: List[int] = []
        for y0, y1 in ys:
            for x0, x1 in xs:
                tot = integral[y1, x1] - integral[y0, x1] - integral[y1, x0] + integral[y0, x0]
                cnt = (y1 - y0) * (x1 - x0)
                out.extend(int((2 * int(t) + cnt) // (2 * cnt)) for t in tot)
        return out, tw, th
    except ImportError:  # pragma: no cover - stdlib fallback (same integers)
        out = []
        for y0, y1 in ys:
            for x0, x1 in xs:
                sums = [0, 0, 0]
                for yy in range(y0, y1):
                    base = yy * w
                    for xx in range(x0, x1):
                        j = (base + xx) * 3
                        sums[0] += rgb[j]
                        sums[1] += rgb[j + 1]
                        sums[2] += rgb[j + 2]
                cnt = (y1 - y0) * (x1 - x0)
                out.extend((2 * v + cnt) // (2 * cnt) for v in sums)
        return out, tw, th


def _clip01(v: float) -> float:
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def compute_quality_from_rgb(
    rgb: Sequence[int], width: int, height: int, orig_width: int, orig_height: int
) -> Dict[str, float]:
    """Computes quality metrics from a row-major RGB uint8 buffer (len = w*h*3)."""
    w = int(width)
    h = int(height)
    n = w * h
    if w <= 0 or h <= 0 or len(rgb) < n * 3:
        raise ValueError("RGB buffer smaller than width*height*3")
    ow = max(1, int(orig_width))
    oh = max(1, int(orig_height))

    lum: List[float] = [0.0] * n
    lum_sum = 0.0
    for i in range(n):
        j = i * 3
        y = (0.299 * rgb[j] + 0.587 * rgb[j + 1] + 0.114 * rgb[j + 2]) / 255.0
        lum[i] = y
        lum_sum += y
    mean_lum = lum_sum / n
    var = 0.0
    for i in range(n):
        d = lum[i] - mean_lum
        var += d * d
    std_lum = math.sqrt(var / n)

    sorted_lum = sorted(lum)
    p05 = sorted_lum[int(math.floor(0.05 * (n - 1)))]
    p95 = sorted_lum[int(math.floor(0.95 * (n - 1)))]

    lap_sum = 0.0
    sob_sum = 0.0
    interior = 0
    for r in range(1, h - 1):
        for c in range(1, w - 1):
            k = r * w + c
            lap = 4.0 * lum[k] - lum[k - 1] - lum[k + 1] - lum[k - w] - lum[k + w]
            lap_sum += abs(lap)
            gx = (
                lum[k - w + 1] + 2.0 * lum[k + 1] + lum[k + w + 1]
                - lum[k - w - 1] - 2.0 * lum[k - 1] - lum[k + w - 1]
            )
            gy = (
                lum[k + w - 1] + 2.0 * lum[k + w] + lum[k + w + 1]
                - lum[k - w - 1] - 2.0 * lum[k - w] - lum[k - w + 1]
            )
            sob_sum += math.sqrt(gx * gx + gy * gy)
            interior += 1
    lap_mean = lap_sum / interior if interior > 0 else 0.0
    sob_mean = sob_sum / interior if interior > 0 else 0.0

    r0 = h // 4
    r1 = max(r0 + 1, (3 * h) // 4)
    c0 = w // 4
    c1 = max(c0 + 1, (3 * w) // 4)
    rg_sum = yb_sum = rg_sq = yb_sq = 0.0
    m = 0
    for r in range(r0, min(r1, h)):
        for c in range(c0, min(c1, w)):
            j = (r * w + c) * 3
            rr = float(rgb[j])
            gg = float(rgb[j + 1])
            bb = float(rgb[j + 2])
            rg = rr - gg
            yb = 0.5 * (rr + gg) - bb
            rg_sum += rg
            yb_sum += yb
            rg_sq += rg * rg
            yb_sq += yb * yb
            m += 1
    m_rg = rg_sum / m
    m_yb = yb_sum / m
    sd_rg = math.sqrt(max(0.0, rg_sq / m - m_rg * m_rg))
    sd_yb = math.sqrt(max(0.0, yb_sq / m - m_yb * m_yb))
    colourfulness = math.sqrt(sd_rg * sd_rg + sd_yb * sd_yb) + 0.3 * math.sqrt(
        m_rg * m_rg + m_yb * m_yb
    )

    return {
        "img_res_adequacy": _clip01((min(ow, oh) - 120.0) / 480.0),
        "img_aspect_balance": 1.0 - _clip01(abs(math.log(ow / oh)) / math.log(3.0)),
        "img_luminance": mean_lum,
        "img_exposure": 1.0 - _clip01(abs(mean_lum - 0.5) / 0.5),
        "img_contrast": _clip01(2.0 * std_lum),
        "img_dynamic_range": p95 - p05,
        "img_sharpness": lap_mean / (lap_mean + SHARPNESS_HALF),
        "img_edge_density": sob_mean / (sob_mean + EDGE_HALF),
        "img_center_vibrancy": _clip01(colourfulness / 150.0),
    }


QUALITY_TIPS: Tuple[Tuple[str, str], ...] = (
    ("img_res_adequacy", "Use a higher-resolution photo (shorter side of at least 600 px)."),
    ("img_aspect_balance", "Crop closer to a square or 4:3 frame so the pet fills the shot."),
    ("img_exposure", "Retake in soft daylight; the photo is too dark or washed out."),
    ("img_dynamic_range", "Increase contrast: avoid flat, hazy light and busy backlighting."),
    ("img_sharpness", "Hold the camera steady or tap to focus on the eyes; the shot looks blurry."),
    ("img_center_vibrancy", "Place the pet in the centre against a plain, colourful background."),
)

QUALITY_TIP_THRESHOLDS: Mapping[str, float] = {
    "img_res_adequacy": 0.5,
    "img_aspect_balance": 0.6,
    "img_exposure": 0.55,
    "img_dynamic_range": 0.35,
    "img_sharpness": 0.25,
    "img_center_vibrancy": 0.12,
}


def heuristic_retake_tips(metrics: Mapping[str, float]) -> List[str]:
    """Heuristic quality checks only (never a model output)."""
    return [
        tip
        for key, tip in QUALITY_TIPS
        if float(metrics.get(key, 1.0)) < QUALITY_TIP_THRESHOLDS[key]
    ]


def load_full_rgb(path: Path) -> Tuple[bytes, int, int]:
    """Decodes a photo at full resolution with EXIF orientation applied (Pillow)."""
    from PIL import Image, ImageOps  # type: ignore

    with Image.open(path) as img:
        oriented = ImageOps.exif_transpose(img)
        rgb_img = oriented.convert("RGB")
        w, h = rgb_img.size
        data = rgb_img.tobytes()
    return data, w, h


def load_downsampled_rgb(path: Path, max_dim: int = DOWNSAMPLE_MAX_DIM) -> Tuple[List[int], int, int, int, int]:
    """Full-resolution EXIF-aware decode + deterministic area downsample."""
    full, w, h = load_full_rgb(path)
    small, tw, th = area_downsample_rgb(full, w, h, max_dim)
    return small, tw, th, w, h


def find_train_images_dir(candidates: Sequence[Path]) -> Optional[Path]:
    for cand in candidates:
        if cand.is_dir() and any(cand.glob("*-1.jpg")):
            return cand
    return None


def extract_dataset_image_quality(
    records: Sequence[Mapping[str, Any]], images_dir: Path, max_dim: int = DOWNSAMPLE_MAX_DIM
) -> Tuple[List[Optional[Dict[str, float]]], int]:
    """Per-row metrics for each listing's first photo (`<PetID>-1.jpg`).

    PetID is used ONLY as a file key to locate the photo; it never becomes a
    feature. Returns (metrics_or_None per row, n_loaded).
    """
    out: List[Optional[Dict[str, float]]] = []
    loaded = 0
    for row in records:
        pet_id = str(row.get("PetID") or "").strip()
        path = images_dir / f"{pet_id}-1.jpg" if pet_id else None
        if path is None or not path.exists():
            out.append(None)
            continue
        try:
            buf, w, h, ow, oh = load_downsampled_rgb(path, max_dim=max_dim)
            out.append(compute_quality_from_rgb(buf, w, h, ow, oh))
            loaded += 1
        except Exception:
            out.append(None)
    return out, loaded


# --------------------------------------------------------------------------
# v3: multi-photo album aggregation (`<PetID>-1.jpg` .. `<PetID>-5.jpg`)
# Mirrored exactly by `albumAggregate` in web/fur_good_v3.js.
# --------------------------------------------------------------------------

MAX_PHOTOS_PER_PET = 5
METRIC_KEYS: Tuple[str, ...] = (
    "img_res_adequacy",
    "img_aspect_balance",
    "img_luminance",
    "img_exposure",
    "img_contrast",
    "img_dynamic_range",
    "img_sharpness",
    "img_edge_density",
    "img_center_vibrancy",
)
# Composite photo quality = mean of the six metrics that have retake tips.
QUALITY_COMPOSITE_KEYS: Tuple[str, ...] = tuple(key for key, _ in QUALITY_TIPS)

# Compact, low-variance album aggregates. There is deliberately NO photo-count
# feature: PhotoAmt already carries the count, and a browser user may upload
# fewer photos than the listing has, which would push a count feature outside
# the training distribution.
ALBUM_FEATURE_NAMES: Tuple[str, ...] = (
    "alb_sharpness_max",
    "alb_sharpness_mean",
    "alb_exposure_mean",
    "alb_exposure_min",
    "alb_contrast_mean",
    "alb_vibrancy_max",
    "alb_quality_mean",
    "alb_quality_max",
    "alb_cover_gap",
    "alb_aspect_consistency",
)


def quality_composite(metrics: Mapping[str, float]) -> float:
    """Mean of the six tip metrics (sequential sum, identical order in JS)."""
    total = 0.0
    for key in QUALITY_COMPOSITE_KEYS:
        total += float(metrics[key])
    return total / len(QUALITY_COMPOSITE_KEYS)


def album_aggregate(photos: Sequence[Mapping[str, float]]) -> Optional[Dict[str, float]]:
    """Album features from the decodable photos, in listing order (first = cover).

    `photos` holds only valid metric dicts (at most MAX_PHOTOS_PER_PET are used).
    Returns None when the album is empty (the caller imputes or zero-fills).
    """
    album = list(photos)[:MAX_PHOTOS_PER_PET]
    n = len(album)
    if n == 0:
        return None
    sharp_max = sharp_sum = exp_sum = con_sum = vib_max = q_sum = q_max = 0.0
    exp_min = 1.0e9
    ab_min = 1.0e9
    ab_max = -1.0e9
    q_first = 0.0
    for i, m in enumerate(album):
        s = float(m["img_sharpness"])
        e = float(m["img_exposure"])
        c = float(m["img_contrast"])
        v = float(m["img_center_vibrancy"])
        ab = float(m["img_aspect_balance"])
        q = quality_composite(m)
        if i == 0:
            q_first = q
            sharp_max = s
            vib_max = v
            q_max = q
        else:
            if s > sharp_max:
                sharp_max = s
            if v > vib_max:
                vib_max = v
            if q > q_max:
                q_max = q
        if e < exp_min:
            exp_min = e
        if ab < ab_min:
            ab_min = ab
        if ab > ab_max:
            ab_max = ab
        sharp_sum += s
        exp_sum += e
        con_sum += c
        q_sum += q
    return {
        "alb_sharpness_max": sharp_max,
        "alb_sharpness_mean": sharp_sum / n,
        "alb_exposure_mean": exp_sum / n,
        "alb_exposure_min": exp_min,
        "alb_contrast_mean": con_sum / n,
        "alb_vibrancy_max": vib_max,
        "alb_quality_mean": q_sum / n,
        "alb_quality_max": q_max,
        "alb_cover_gap": q_max - q_first,
        "alb_aspect_consistency": 1.0 - (ab_max - ab_min),
    }


def extract_dataset_album_quality(
    records: Sequence[Mapping[str, Any]],
    images_dir: Path,
    max_photos: int = MAX_PHOTOS_PER_PET,
    max_dim: int = DOWNSAMPLE_MAX_DIM,
) -> Tuple[List[List[Optional[Dict[str, float]]]], Dict[str, int]]:
    """Per-row metrics for `<PetID>-1.jpg` .. `<PetID>-<max_photos>.jpg` (None if missing).

    PetID is used ONLY as a file key; it never becomes a feature. Index 0 of each
    row is the cover photo (`-1.jpg`), identical to the v2 cover extraction.
    Returns (per-row photo lists, counters).
    """
    cap = max(1, min(int(max_photos), MAX_PHOTOS_PER_PET))
    out: List[List[Optional[Dict[str, float]]]] = []
    stats = {"rows_with_any_photo": 0, "photos_loaded": 0, "photos_failed": 0, "covers_loaded": 0}
    for row in records:
        pet_id = str(row.get("PetID") or "").strip()
        photos: List[Optional[Dict[str, float]]] = []
        for k in range(1, cap + 1):
            path = images_dir / f"{pet_id}-{k}.jpg" if pet_id else None
            if path is None or not path.exists():
                photos.append(None)
                continue
            try:
                buf, w, h, ow, oh = load_downsampled_rgb(path, max_dim=max_dim)
                photos.append(compute_quality_from_rgb(buf, w, h, ow, oh))
                stats["photos_loaded"] += 1
            except Exception:
                photos.append(None)
                stats["photos_failed"] += 1
        if any(p is not None for p in photos):
            stats["rows_with_any_photo"] += 1
        if photos and photos[0] is not None:
            stats["covers_loaded"] += 1
        out.append(photos)
    return out, stats
