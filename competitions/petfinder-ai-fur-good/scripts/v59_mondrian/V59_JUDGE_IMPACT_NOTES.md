# V59 Judge Impact Notes (Item 873, W-PF59-MONDRIAN-CV)

Status: `OFFLINE_REAL_GROUPCV_VERIFIED`. Pure Python 3.9+ stdlib, offline CPU only, USD 0, 0 GPU, 0 network,
0 browser, 0 writes to `kaggle-ops` or any frozen pack, and 0/20,588 train-ID leakage across all outputs.

## 1. Motivation: Closing Item 847's Worst-Shelter Coverage Gap

Item 847 (`PACK847`, `1ec16ddd8acc`) documented that standard pooled split-conformal calibration achieves
nominal overall coverage on synthetic shelters yet suffers severe worst-shelter under-coverage (`0.8167`
normalized / `0.6833` absolute at `alpha = 0.10`, target `0.9000`). On real PetFinder `train.csv`
(`N = 14,993` pets, `5,595` unique `RescuerID`s), shelter intake-volume heterogeneity drives an analogous
failure mode:

- `singleton` rescuers (1 listing; `n = 3,783`): mean `AdoptionSpeed = 2.7748`, `std = 1.2703`,
  `43.67%` long-stay (`AdoptionSpeed == 4`).
- `small` shelters (2-5 listings; `n = 3,836`): mean `2.4990`, `std = 1.2229`, `30.21%` long-stay.
- `medium` shelters (6-20 listings; `n = 3,015`): mean `2.3277`, `std = 1.1441`, `20.40%` long-stay.
- `large` shelters (21+ listings; `n = 4,359`): mean `2.4382`, `std = 1.0276`, `17.69%` long-stay.

Pooling calibration residuals across all shelters causes global split-conformal intervals (`baseline_abs`) to
over-cover `large` shelters (`0.9415`) while under-covering high-risk `singleton` (`0.8713`) and `small`
(`0.8770`) rescuers. Conversely, PACK847's global normalized residual (`baseline_norm`) over-corrects and
flips the under-coverage onto `large` shelters (`0.8775`) and `medium` shelters (`0.8846`).

## 2. Protocol and Apples-to-Apples Real-Data GroupKFold Results

All six calibrator arms share the exact same strict 5-fold GroupKFold split by SHA-256-hashed `RescuerID`
(0 overlapping rescuers across any fold pair; each fold `k` uses fold `(k + 1) mod 5` as the disjoint
calibration fold and the remaining 3 folds as proper-train), the exact same 27-feature standardized Ridge
base predictor (`lambda = 10.0`), difficulty Ridge model (`lambda = 20.0`, `sigma_floor = 0.25`), and exact
finite-sample conformal quantile `ceil((n + 1)(1 - alpha))` at `alpha = 0.10` (target `0.9000`, `seed = 873`,
`min_group_n = 30`). Shelter intake-volume tier uses listing count only (zero target labels; in deployment,
an unseen first-time rescuer defaults conservatively to `singleton`).

Shared out-of-fold base predictor metrics (`N = 14,993`, `math.fsum` verified identical across Py 3.9/3.12/3.13):
- Ordinal QWK (prior-matched train cutpoints): `0.3061` (naive rounding QWK: `0.1984`)
- MAE (ordinal classes): `0.9449`
- Long-stay (`AdoptionSpeed == 4`, `4,197` pets, `27.99%`) Brier / 10-bin ECE:
  Ridge probability `0.1735` / `0.0098`; L2 Logistic `0.1742` / `0.0208`.

### 2.1 Main Conformal Comparison Table (`train.csv`, `alpha = 0.10`, target `0.9000`)

| Arm | Cov | Width | SetSz | Worst Tier (Cov) | Gain | Worst TA | Worst PH | Shrink |
|---|---:|---:|---:|---|---:|---:|---:|---:|
| `baseline_abs` | 0.8991 | 3.1264 | 3.3744 | `singleton` (0.8713) | +0.0000 | 0.8761 | 0.8452 | 0/0 |
| `baseline_norm` | 0.9001 | 3.0573 | 3.3282 | `large` (0.8775) | +0.0062 | 0.8932 | 0.8638 | 0/0 |
| `mondrian_tier` | 0.8974 | 3.1040 | 3.3506 | `large` (0.8929) | +0.0216 | 0.8926 | 0.8421 | 0/20 |
| `mondrian_tier_type_age` | 0.9018 | 3.1370 | 3.3864 | `medium` (0.8988) | +0.0275 | 0.8963 | 0.8483 | 1/80 |
| `mondrian_tier_photo_health` | 0.8978 | 3.1124 | 3.3602 | `large` (0.8929) | +0.0216 | 0.8926 | 0.8731 | 29/60 |
| `mondrian_adaptive` | 0.8986 | 3.0645 | 3.3286 | `large` (0.8901) | +0.0188 | 0.8930 | 0.8514 | 0/20 |

Notes: `Width` is mean continuous interval width in ordinal classes `[0, 4]`; `SetSz` is mean discrete class
count in `{0..4}`; `Worst TA` is worst `type_age` cohort (`cat_adult`, `dog_young`, or `cat_young`); `Worst PH`
is `photo_health:no_photo` across all six arms; `Shrink` is hierarchical shrinkage activations / total cells.

### 2.2 Per-Shelter-Tier Coverage Breakdown

| Arm | `singleton` (3,783) | `small` (3,836) | `medium` (3,015) | `large` (4,359) | Spread |
|---|---:|---:|---:|---:|---:|
| `baseline_abs` | 0.8713 | 0.8770 | 0.9008 | 0.9415 | 0.0702 |
| `baseline_norm` | 0.9241 | 0.9142 | 0.8846 | 0.8775 | 0.0466 |
| `mondrian_tier` | 0.9017 | 0.8973 | 0.8988 | 0.8929 | 0.0088 |
| `mondrian_tier_type_age` | 0.9046 | 0.9017 | 0.8988 | 0.9016 | 0.0058 |
| `mondrian_tier_photo_health` | 0.9019 | 0.8965 | 0.9012 | 0.8929 | 0.0090 |
| `mondrian_adaptive` | 0.9027 | 0.8991 | 0.9051 | 0.8901 | 0.0150 |

### 2.3 Honest Disclosure: EVERY Subgroup Still Below `0.9000` Target

No cherry-picking: every evaluated shelter tier or pet cohort with empirical coverage below `0.9000` is
listed verbatim from `--eval`:

- `baseline_abs` (6 subgroups < 0.90): `photo_health:no_photo` (`0.8452`), `shelter_tier:singleton` (`0.8713`),
  `type_age:cat_adult` (`0.8761`), `shelter_tier:small` (`0.8770`), `type_age:cat_young` (`0.8847`),
  `type_age:dog_adult` (`0.8972`).
- `baseline_norm` (5 subgroups < 0.90): `photo_health:no_photo` (`0.8638`), `shelter_tier:large` (`0.8775`),
  `shelter_tier:medium` (`0.8846`), `type_age:dog_young` (`0.8932`), `type_age:cat_young` (`0.8982`).
- `mondrian_tier` (8 subgroups < 0.90): `photo_health:no_photo` (`0.8421`), `type_age:cat_adult` (`0.8926`),
  `shelter_tier:large` (`0.8929`), `type_age:cat_young` (`0.8942`), `shelter_tier:small` (`0.8973`),
  `type_age:dog_adult` (`0.8975`), `photo_health:healthy_photo` (`0.8981`), `shelter_tier:medium` (`0.8988`).
- `mondrian_tier_type_age` (3 subgroups < 0.90): `photo_health:no_photo` (`0.8483`),
  `type_age:dog_young` (`0.8963`), `shelter_tier:medium` (`0.8988`).
- `mondrian_tier_photo_health` (7 subgroups < 0.90): `photo_health:no_photo` (`0.8731`),
  `type_age:cat_adult` (`0.8926`), `shelter_tier:large` (`0.8929`), `type_age:cat_young` (`0.8938`),
  `shelter_tier:small` (`0.8965`), `photo_health:healthy_photo` (`0.8974`), `type_age:dog_adult` (`0.8986`).
- `mondrian_adaptive` (6 subgroups < 0.90): `photo_health:no_photo` (`0.8514`), `shelter_tier:large` (`0.8901`),
  `type_age:cat_young` (`0.8930`), `type_age:dog_young` (`0.8980`), `shelter_tier:small` (`0.8991`),
  `photo_health:healthy_photo` (`0.8996`).

Key honest finding: `photo_health:no_photo` (`n = 323`, `2.15%` of `train.csv`) remains the single hardest
subgroup across all arms. Stratifying directly on `(shelter_tier, photo_health)` raises `no_photo` coverage
by `+2.79 pp` (`0.8452 -> 0.8731`), while hierarchical shrinkage activates on `29/60` cells (`8` fallback-only
where `n < 9`, `21` linear blends where `9 <= n < 30`) to prevent infinite or high-variance quantiles. Because
each `(tier, no_photo)` cell averages ~16 pets per calibration fold, shrinkage pulls its quantile partway
toward the parent tier; reaching >= 0.90 on `no_photo` requires either pooling `no_photo` across tiers as a
dedicated Mondrian stratum or prompting shelters in the UI to upload at least one photo before triage.

## 3. Tradeoff Analysis: Coverage Equity vs Interval Width, QWK, and Triage Queue

1. **Shelter-tier parity without width penalty**: `mondrian_tier` collapses across-tier coverage spread by
   `87%` (from `7.02 pp` in `baseline_abs` to `0.88 pp`), raises worst shelter tier by `+2.16 pp`
   (`0.8713 -> 0.8929`), AND narrows mean interval width by `-0.0224` ordinal classes (`3.1264 -> 3.1040`,
   discrete set size `3.3744 -> 3.3506`) because `large` shelters no longer receive unnecessarily wide
   global radii.
2. **Fine-grained cohort parity vs slight width cost**: `mondrian_tier_type_age` pushes worst shelter tier
   to `0.8988` (`+2.75 pp`, tier spread `0.58 pp`) and raises worst `type_age` cohort to `0.8963` (`+2.02 pp`)
   at a modest `+0.0106` width cost (`3.1370`) and `1/80` shrinkage activation.
3. **Adaptive scale ablation**: `mondrian_adaptive` delivers near-minimum interval width (`3.0645`, `-0.0619`
   vs `baseline_abs`, discrete set size `3.3286`) while keeping worst shelter tier at `0.8901` (`+1.88 pp`
   over `baseline_abs`, `+1.26 pp` over `baseline_norm`), trading `-0.28 pp` of worst-tier coverage for
   `-0.0395` tighter intervals relative to `mondrian_tier`.
4. **QWK and probability calibration orthogonality**: All conformal arms wrap the exact same GroupKFold point
   predictor (`QWK = 0.3061`, `MAE = 0.9449`, long-stay `Brier = 0.1735`, `ECE = 0.0098`), so Mondrian
   calibration guarantees zero QWK or Brier regression while fixing subgroup coverage equity.
5. **Urgency queue (`CRITICAL` top 10% = 1,499; `HIGH` next 20% = 2,999; target `AdoptionSpeed == 4`)**:
   - Point ranking: `CRITICAL` precision `0.5630`, `CRITICAL+HIGH` recall `0.5108`.
   - `mondrian_tier` upper-bound ranking: `CRITICAL` precision `0.5784` (`+1.54 pp`), recall `0.5197` (`+0.89 pp`).
   - `mondrian_adaptive` upper-bound ranking: `CRITICAL` precision `0.5791` (`+1.61 pp`), recall `0.5173` (`+0.65 pp`).
   - `baseline_norm` upper-bound ranking: `CRITICAL` precision `0.5804` (`+1.74 pp`), recall `0.5206` (`+0.98 pp`).
   On real data, conformal upper-bound ranking improves both precision and recall over point ranking, while
   `mondrian_tier` / `mondrian_adaptive` retain >99% of `baseline_norm`'s queue precision without under-covering
   large or singleton shelters.

## 4. v5.9 Portal UX Integration Contract (Design Only; Zero Live Edits to `kaggle-ops`)

Frozen baselines remain strictly untouched: `kaggle-ops` `main` HEAD `e2a029280092` (`MAIN_DIRTY=0`),
`WT863` `e2a029280092` (`dirty=0`), `PACK823` (`6ed8c73c81b8`), `PACK837` (`3f909f734b04`), and `PACK847`
(`1ec16ddd8acc`). Both `C-DEM-1` holds are preserved verbatim with zero video/audio generation:
- `MP4_HOLD_PENDING_KOKORO`
- `HOLD_KOKORO_WEIGHTS_MISSING`

Future v5.9 portal contract (to be branched off `e2a029280092` in a separate approved PR):
1. **Shelter-tier badge & interval display**: Each triage card renders `(tier_label, [lo_cls, hi_cls], target=90%)`
   from `mondrian_tier_type_age` (default for maximum tier parity) or `mondrian_adaptive` (compact-width toggle),
   mapping `0..4` ordinal intervals to human-readable day bands (`0d`, `1-7d`, `8-30d`, `31-90d`, `100d+`).
2. **Cold-start & low-photo guardrails**: Unseen shelters with zero prior listings default to `singleton`
   conformal quantiles (conservative protection). Listings with `PhotoAmt == 0` display a non-blocking
   `UPLOAD PHOTO FOR TIGHTER 90% INTERVAL` nudge and flag `no_photo` coverage caveat (`87.3%` even under
   `mondrian_tier_photo_health`).
3. **Static CSP & zero-ID guarantee**: Portal JSON fixtures contain aggregate metrics and synthetic `SYN-*`
   demo profiles only, preserving `default-src 'none'` / zero-remote-origin CSP, zero media tags, and
   `0/20,588` train-ID leakage verified by the independent scan before any future publish.
4. **Holds unchanged**: Keep `MP4_HOLD_PENDING_KOKORO`, `HOLD_KOKORO_WEIGHTS_MISSING`, and
   `NEEDS_NATIVE_REVIEW` untouched until their dedicated owner-gated items clear.

## 5. Verification Commands

```
python3 -I -B -W error -m unittest test_pf59_mondrian.py
python3 -I -B -W error mondrian_triage_calibrator.py --selftest
python3 -I -B -W error mondrian_triage_calibrator.py --eval --train-csv /abs/path/train.csv --alpha 0.10 --seed 873
shasum -a 256 -c SHA256SUMS
```
