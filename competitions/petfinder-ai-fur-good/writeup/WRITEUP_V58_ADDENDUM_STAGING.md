# Writeup addendum (staging, v5.8): calibrated triage and trilingual shelter posters

Status: `UNVERIFIED_OFFLINE`, staging only. This file is not part of the live v5.7 Writeup
(`writeup/WRITEUP_V56_UNIFIED.md` is unchanged) and nothing here is published until a later item promotes it.
Every number below comes from a synthetic cohort and every poster from a synthetic profile; no real PetFinder
train or test row was used for modeling or rendering, no GPU was used and no network was touched.

## Calibrated triage for shelters

A shelter does not only need a point guess of how long a pet will wait; it needs to know how sure that guess is.
The v5.8 calibrator wraps a ridge baseline in GroupCV split-conformal intervals: 4 shelter-disjoint folds, and in
every fold the train, calibration and test shelters are pairwise disjoint, so the interval is calibrated on
shelters the model never saw. The quantile is the `ceil((n + 1)(1 - alpha))`-th smallest calibration score.
Three interval kinds are compared: `abs` (constant width), `norm` (locally adaptive width from a ridge difficulty
model) and `naive` (the uncalibrated in-sample residual quantile, shown only as the baseline to beat).

The table below is the verbatim `--format md` output of
`scripts/v58_impact/shelter_triage_uncertainty_calibrator.py --demo-cohort --seed 847 --alpha 0.10,0.20`
(JSON output sha256 prefix `b99a940f03ee`, markdown `1a31636c31ef`); `tests/test_v58_impact_wire.py` re-runs it.

<!-- BEGIN PF58 CALIBRATOR MD -->
# PF58 shelter triage: GroupCV split-conformal summary (synthetic)

Cohort: seed 847, 8 shelters x 60 pets = 480 rows; 4 shelter-disjoint folds.

| alpha | method | target | coverage | mean width (days) | worst shelter | worst cov |
|---|---|---|---|---|---|---|
| 0.10 | abs | 0.9000 | 0.8896 | 29.6147 | SYN-SH-06 | 0.6833 |
| 0.10 | norm | 0.9000 | 0.8896 | 30.2553 | SYN-SH-06 | 0.8167 |
| 0.10 | naive | 0.9000 | 0.8708 | 27.9832 | SYN-SH-07 | 0.7667 |
| 0.20 | abs | 0.8000 | 0.7979 | 24.5601 | SYN-SH-06 | 0.5333 |
| 0.20 | norm | 0.8000 | 0.7979 | 25.2530 | SYN-SH-06 | 0.7000 |
| 0.20 | naive | 0.8000 | 0.7542 | 22.7587 | SYN-SH-06 | 0.5667 |

Urgency queue (alpha 0.10, long stay = top 30% true wait, n=144):

| ranking | CRITICAL precision | recall in CRITICAL+HIGH |
|---|---|---|
| point (uncalibrated) | 0.6250 | 0.5417 |
| conformal upper | 0.6667 | 0.5069 |

Pets changing tier: 54.
<!-- END PF58 CALIBRATOR MD -->

Honest reading:

- Pooled coverage of both conformal kinds sits near nominal (0.8896 at target 0.90, 0.7979 at target 0.80), while
  the naive quantile undercovers (0.8708 and 0.7542).
- Worst-shelter coverage stays well below nominal under group shift: 0.8167 (`norm`) and 0.6833 (`abs`) at target
  0.90. Any public claim must quote the worst-shelter number next to the pooled one. Locally adaptive `norm`
  intervals lift the worst shelter the most.
- Ranking the queue by the conformal upper bound raises CRITICAL precision (0.6250 to 0.6667) but lowers
  CRITICAL+HIGH recall (0.5417 to 0.5069); 54 of 480 pets change tier. It is a trade-off, not a free win.

## Trilingual shelter posters

The staging route `web/v58_shelter_posters/` serves 27 offline cards (3 synthetic profiles x en / bm / zh x
WhatsApp `1080x1080`, Instagram `1080x1350`, Xiaohongshu `1242x1660`), each as a single-file HTML page with an
inline SVG plus a standalone SVG, pinned byte for byte by the generator `manifest.json`. Cards carry a
`default-src 'none'` CSP, no scripts, no images, no links and no external fonts; every text node and attribute is
escaped, and the only `http` string is the mandatory SVG namespace. BM and ZH copy is `NEEDS_NATIVE_REVIEW`.

## Provenance and limits

- Source: Item 847 frozen pack (`SHA256SUMS` sha256 `1ec16ddd8acc`), copied byte for byte to
  `scripts/v58_impact/`; the route files are the unmodified output of its `--demo` mode.
- If real-data intervals are wanted later, the same protocol must run inside the Kaggle notebook only, with IDs kept
  out of every exported artifact and the train-ID leak scan re-run before publishing.
- The v5.7 live routes, the portal, the live Writeup and both `C-DEM-1` holds are untouched by this addendum.
