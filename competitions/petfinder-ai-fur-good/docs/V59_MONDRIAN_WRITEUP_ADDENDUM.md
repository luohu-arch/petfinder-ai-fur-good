# PetFinder v5.9 Writeup Addendum: Mondrian Conformal Triage Calibration

Status: `STAGING_ADDITIVE_ONLY` (`staging route not yet linked from v56_portal`). Branched off frozen
`kaggle-ops` `main` HEAD `e2a029280092` on local branch `feat/petfinder-v59-mondrian` with strictly additive
files only and zero edits to live v5.8 files or `web/v56_portal/`. Pure Python 3.9+ stdlib, offline CPU only,
USD 0, 0 GPU, 0 network, 0 browser, and `0/20,588` raw train-ID leakage across all vendored and authored files.

## 1. Verified 5-Fold GroupKFold Real-Data Results (`train.csv`)

Vendored calibrator: `scripts/v59_mondrian/mondrian_triage_calibrator.py` (byte-exact from `PACK873`,
`SHA256SUMS` `643cf05f4aff`, `3/3 OK`). Deterministic CLI hashes reproduced across Python `3.9.6`, `3.12.14`,
and `3.13.18` under `-I -B -W error`:
- `--selftest`: `a5081048a7ef` (`788` bytes)
- `--eval --train-csv <train.csv> --alpha 0.10 --seed 873`: `4dd9b9043f62` (`13,551` bytes, stored verbatim at
  `web/v59_mondrian_triage/mondrian_eval_snapshot.json`)

Protocol: strict 5-fold GroupKFold by SHA-256-hashed `RescuerID` on real PetFinder `train.csv` (`N = 14,993`
pets, `5,595` unique rescuers, `0` cross-fold rescuer overlap across all 10 fold pairs; disjoint 3-fold proper
train, 1-fold calibration, 1-fold test per fold; `alpha = 0.10`, target `0.9000`, `seed = 873`,
`min_group_n = 30`). All six conformal arms wrap the exact same 27-feature standardized Ridge base predictor:
- Shared base OOF metrics: ordinal QWK (prior-matched cutpoints) `0.3061` (naive rounding `0.1984`),
  MAE `0.9449`, long-stay (`AdoptionSpeed == 4`, `n = 4,197`, `27.99%`) Ridge Brier `0.1735` / ECE `0.0098`,
  L2 Logistic Brier `0.1742` / ECE `0.0208`.

### 1.1 Six-Arm Conformal Comparison (`alpha = 0.10`, target `0.9000`)

| Arm | Overall Cov | Width | SetSz | Worst Tier (Cov) | Gain vs Abs | Worst TA | no_photo | Shrink |
|---|---:|---:|---:|---|---:|---:|---:|---:|
| `baseline_abs` | 0.8991 | 3.1264 | 3.3744 | `singleton` (0.8713) | +0.0000 | 0.8761 | 0.8452 | 0/0 |
| `baseline_norm` | 0.9001 | 3.0573 | 3.3282 | `large` (0.8775) | +0.0062 | 0.8932 | 0.8638 | 0/0 |
| `mondrian_tier` | 0.8974 | 3.1040 | 3.3506 | `large` (0.8929) | +0.0216 | 0.8926 | 0.8421 | 0/20 |
| `mondrian_tier_type_age` | 0.9018 | 3.1370 | 3.3864 | `medium` (0.8988) | +0.0275 | 0.8963 | 0.8483 | 1/80 |
| `mondrian_tier_photo_health` | 0.8978 | 3.1124 | 3.3602 | `large` (0.8929) | +0.0216 | 0.8926 | 0.8731 | 29/60 |
| `mondrian_adaptive` | 0.8986 | 3.0645 | 3.3286 | `large` (0.8901) | +0.0188 | 0.8930 | 0.8514 | 0/20 |

### 1.2 Per-Shelter-Tier Coverage and Spread Collapse

| Arm | `singleton` (3,783) | `small` (3,836) | `medium` (3,015) | `large` (4,359) | Spread |
|---|---:|---:|---:|---:|---:|
| `baseline_abs` | 0.8713 | 0.8770 | 0.9008 | 0.9415 | 7.02 pp |
| `baseline_norm` | 0.9241 | 0.9142 | 0.8846 | 0.8775 | 4.66 pp |
| `mondrian_tier` | 0.9017 | 0.8973 | 0.8988 | 0.8929 | 0.88 pp |
| `mondrian_tier_type_age` | 0.9046 | 0.9017 | 0.8988 | 0.9016 | 0.58 pp |
| `mondrian_tier_photo_health` | 0.9019 | 0.8965 | 0.9012 | 0.8929 | 0.90 pp |
| `mondrian_adaptive` | 0.9027 | 0.8991 | 0.9051 | 0.8901 | 1.50 pp |

Key gains:
- `mondrian_tier` cuts across-tier coverage spread by `87%` (`7.02 pp -> 0.88 pp`), lifts worst shelter tier
  by `+2.16 pp` (`0.8713 -> 0.8929`), and simultaneously tightens mean interval width (`3.1264 -> 3.1040`).
- `mondrian_tier_type_age` further cuts tier spread to `0.58 pp` and raises worst shelter tier to `0.8988`
  (`+2.75 pp`) and worst `type_age` cohort to `0.8963` (`+2.02 pp`) at a `+0.0106` width cost.
- `mondrian_adaptive` achieves near-minimum interval width (`3.0645`, `-0.0619` vs `baseline_abs`) while
  holding worst shelter tier at `0.8901` (`+1.88 pp` vs `baseline_abs`, `+1.26 pp` vs `baseline_norm`).
- Urgency queue (`CRITICAL` 1,499 / `HIGH` 2,999 / `STANDARD` 10,495 for `AdoptionSpeed == 4`): conformal
  upper-bound ranking lifts precision and recall over point ranking (`0.5630` / `0.5108`) to `0.5784` /
  `0.5197` (`mondrian_tier`) and `0.5791` / `0.5173` (`mondrian_adaptive`).

## 2. Independent Blind Review Summary (`Item 881`)

`Item 881` (`W-PF59-BLIND-REV`, report hash `af68f1bb143e`) audited `PACK873` offline and issued verdict
**`CLOSE_GO (0B/0I/4N)`**:
- Verified `3/3 OK` checksums, Python 3.9 AST/stdlib-only compliance, `0/20,588` raw train-ID hits, 6-way
  byte-identical CLI outputs across Python 3.9.6 / 3.12.14 / 3.13.18 (`<= 41.08 MiB` peak RSS), `0` quantile
  discrepancies across `3,992` finite-sample test cases, and independent from-scratch recomputation matching
  every headline metric to 4 decimal places.
- Four non-blocking Nits recorded for future hardening (frozen `PACK873` kept byte-exact in this staging PR):
  - `N1`: Run `test_pf59_mondrian.py` directly (`python3 -I -B -W error scripts/v59_mondrian/test_pf59_mondrian.py`)
    rather than `-I -m unittest` because `-I` omits `cwd` from `sys.path`.
  - `N2`: Extreme malformed CSV inputs (`csv.Error` over 131,072-byte fields, NUL byte on Py 3.9, `1e200`
    `OverflowError`) exit `rc=1` instead of `rc=2` `REFUSED:`.
  - `N3`: Duplicate CSV headers, trailing extra columns, whitespace-only `RescuerID`, and read-only symlinks
    are currently accepted (`rc=0`, zero write-side risk).
  - `N4`: Prospective shelter-volume disclosure and 24-feature ablation (detailed in Section 4 below).

## 3. Honest `no_photo` Subgroup Limitation

Across all six conformal arms, `photo_health:no_photo` (`n = 323`, `2.15%` of `train.csv`) remains below the
`0.9000` nominal target. Stratifying directly on `(shelter_tier, photo_health)` via
`mondrian_tier_photo_health` improves `photo_health:no_photo` coverage from `0.8452` to `0.8731` (`+2.79 pp`),
which is still `< 0.90` because each `(tier, no_photo)` calibration cell averages `323 / 20 = 16.15` pets per
fold and triggers hierarchical shrinkage on `29/60` cells (`8` fallback-only where `n <= 8`, `21` linear blends
where `9 <= n <= 29`). Reaching `>= 0.90` on `no_photo` requires either pooling `no_photo` across shelter tiers
into a single dedicated stratum or prompting shelters in the UI to upload at least one photo before triage.

## 4. Full-Snapshot Tier-Count Ablation Note (`Item 881 N4`)

Because GroupKFold places every listing of a `RescuerID` into the same fold, `full_dataset_count(r) ==
in_fold_count(r)` for all `5,595/5,595` rescuers (`0` mismatches) and uses zero `AdoptionSpeed` labels, so
cross-fold leakage is strictly zero. However, because `train.csv` has no intake timestamps, the offline CV
count reflects each rescuer's full-snapshot listing total (established-shelter volume) and enters three
predictor features (`log1p_shelter_volume`, `tier_singleton`, `tier_large`).

Item 881 ran an independent 24-feature ablation removing those three shelter-volume predictors:
- Base OOF metrics changed only marginally: QWK `0.3035` (`-0.0026`), MAE `0.9484` (`+0.0035`).
- Mondrian worst-tier coverage actually strengthened: `mondrian_tier` `0.9009` (vs `0.8929`),
  `mondrian_tier_type_age` `0.8992` (vs `0.8988`), and `mondrian_adaptive` `0.8962` (vs `0.8901`).

In live deployment, an unseen first-time shelter defaults conservatively to `singleton` until its observed
listing count crosses the `small` / `medium` / `large` thresholds.

## 5. Staging Isolation and C-DEM-1 Holds

- Route staging: `web/v59_mondrian_triage/index.html` is a `staging route not yet linked from v56_portal`.
  Linking into `web/v56_portal/` and re-pinning v5.8 portal tests is deferred to a separate post-review PR.
- Both `C-DEM-1` holds remain strictly preserved verbatim with zero video or audio generation:
  - `MP4_HOLD_PENDING_KOKORO`
  - `HOLD_KOKORO_WEIGHTS_MISSING`
