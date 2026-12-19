#!/usr/bin/env python3
"""Millisecond, privacy-safe photo-quality signals (Pillow <-> HTML5 Canvas parity).

`compute_quality_from_rgb` is pure-Python math over a downsampled RGB byte
buffer and is mirrored exactly by `computeImageQuality` in
`web/fur_good_v2.js`; tests assert `max_abs_diff < 1e-6` on identical buffers.
Pillow is only used to decode + downsample historical training photos.

Signals (all in [0, 1]):
  img_res_adequacy     shorter original side vs 120..600 px
  img_aspect_balance   1 - |ln(W/H)| / ln(3)
  img_luminance        mean Rec.601 luma
  img_exposure         1 - |luma - 0.5| / 0.5
  img_contrast         2 * luma standard deviation (clipped)
  img_dynamic_range    luma p95 - p5
  img_sharpness        mean |4-neighbour Laplacian| * 8 (clipped)
  img_edge_density     mean Sobel magnitude * 2 (clipped)
  img_center_vibrancy  Hasler-Suesstrunk colourfulness of the centre crop / 150
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

DOWNSAMPLE_MAX_DIM = 64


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
        "img_sharpness": _clip01(lap_mean * 8.0),
        "img_edge_density": _clip01(sob_mean * 2.0),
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


def load_downsampled_rgb(path: Path, max_dim: int = DOWNSAMPLE_MAX_DIM) -> Tuple[List[int], int, int, int, int]:
    """Decodes a photo with Pillow and downsamples to <= max_dim (requires Pillow)."""
    from PIL import Image  # type: ignore

    with Image.open(path) as img:
        orig_w, orig_h = img.size
        try:
            img.draft("RGB", (max_dim * 2, max_dim * 2))
        except Exception:  # pragma: no cover - non-JPEG formats
            pass
        rgb_img = img.convert("RGB")
        scale = min(1.0, max_dim / float(max(rgb_img.size)))
        tw = max(8, int(round(rgb_img.size[0] * scale)))
        th = max(8, int(round(rgb_img.size[1] * scale)))
        small = rgb_img.resize((tw, th), Image.BILINEAR)
        data = list(small.tobytes())
    return data, tw, th, orig_w, orig_h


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
