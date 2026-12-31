# AI Fur Good v5.9: calibrated, honest adoption triage for PetFinder.my rescuers

## 1. Summary

AI Fur Good is an offline, static web toolkit for Malaysian rescuers who list pets on PetFinder.my. It estimates how
long a listing may wait (the competition `AdoptionSpeed` target, classes 0 to 4), wraps that estimate in a
calibrated conformal interval, turns it into a CRITICAL / HIGH / STANDARD triage queue, and helps the rescuer act
on it with printable trilingual posters. The current release is live on GitHub Pages:

`https://luohu-arch.github.io/petfinder-ai-fur-good/`

Every number here comes from a pinned, re-runnable artifact (frozen pack checksums, the evaluation snapshot
served on the live site, or the Item 902 live verification). Anything unmeasured carries one of four honesty
labels: `[simulated]`, `NOT_YET_RUN`, `UNMEASURED_PENDING_PILOT` or `NEEDS_NATIVE_REVIEW`.

## 2. Live release facts (verified in Item 902)

- Release verdict: `LIVE_GO V59 cef48668f8c1`. The `main` branch was fast-forwarded (no force push) to commit
  `cef48668f8c1`, then the `pages.yml` workflow deployed it in run `52971726325` with conclusion `success`.
- 10 live routes, each fetched with HTTP 200 and byte-identical to the repository `web/` folder:

| Route | What it is |
|---|---|
| `/` | original AI Fur Good page (site root) |
| `/v5/` | v5 page |
| `/v51/` | v5.1 page |
| `/v52/` | v5.2 page, kept as the rollback route |
| `/v56/` | v5.6 shelter workflow (score a synthetic listing, read triage notes) |
| `/v56_photo_enhancer/` | v5.6 in-browser photo enhancer, zero upload |
| `/v56_portal/` | judge portal: the start page that links every other route |
| `/v56_share_studio/` | v5.6 adoption and fundraising card editor |
| `/v58_shelter_posters/` | v5.8 trilingual shelter posters |
| `/v59_mondrian_triage/` | v5.9 Mondrian conformal triage report |

- 6 JSON manifests pin the static files by size and SHA-256: `/v56/MANIFEST.json`,
  `/v56_photo_enhancer/MANIFEST.json`, `/v56_portal/MANIFEST.json`, `/v56_share_studio/MANIFEST.json`,
  `/v58_shelter_posters/manifest.json` and `/v59_mondrian_triage/MANIFEST.json`. The v5.9 manifest records
  `staged_only=false` and lists both demo-video holds.
- Link audit: 90 unique relative targets, all HTTP 200 and byte-identical; 0 external URLs, 0 broken links.
- Train-ID firewall: `0/20,588` raw `train.csv` identifiers (14,993 `PetID` plus 5,595 `RescuerID`) appear
  anywhere in the 101 unique live URLs that were fetched and scanned.

## 3. The problem we target

The listings that wait longest most need early help: a better photo, a fee review, a wider share. A rescuer
with limited hours must choose where to act first and know how far to trust that ranking. A point prediction
hides its uncertainty; a single pooled uncertainty band hides who it fails. v5.9 targets that second problem.

## 4. v5.8: trilingual shelter posters

The `/v58_shelter_posters/` route serves 54 offline poster files: 27 cards, each as a single-file HTML page and a
standalone SVG. The cards cover three synthetic profiles (`SYN-MY-0001` to `SYN-MY-0003`, all `[simulated]`),
three languages (English, Bahasa Melayu, Simplified Chinese) and three share formats (WhatsApp square, Instagram
portrait, Xiaohongshu portrait). All 54 files matched the live `manifest.json` sizes and SHA-256 in Item 902.
Cards have no scripts, images or external links and carry a `default-src 'none'` content security policy, so
they print offline. The generator refuses free text with URLs or phone-like digit runs. The QR box is a
placeholder that encodes nothing, and the Bahasa Melayu and Chinese copy is `NEEDS_NATIVE_REVIEW`.

## 5. v5.9: Mondrian conformal triage on the real training data

### 5.1 Why pooled calibration is not enough

We group rescuers into shelter-size tiers by listing count only (no labels used): `singleton` (1 listing),
`small` (2 to 5), `medium` (6 to 20) and `large` (21 or more). Long-stay rates differ sharply across tiers, so
one pooled conformal quantile over-covers large rescuers and under-covers the singletons most at risk.

### 5.2 Protocol

- Data: the competition `train.csv`, N=14993 pets and 5,595 unique rescuers.
- Split: strict 5-fold GroupKFold by hashed `RescuerID` (0 rescuer overlap): three folds train, one disjoint
  fold calibrates, one tests.
- Base predictor: one 27-feature standardized Ridge model shared by every arm.
- Conformal setting: `alpha = 0.10` (target coverage `0.9000`), exact finite-sample quantile, `seed = 873`,
  minimum calibration group size 30 with hierarchical shrinkage below it.

Shared out-of-fold base metrics (from `PACK873` and the live snapshot): ordinal QWK `0.3061` (naive rounding
`0.1984`), MAE `0.9449`, and for long stay (`AdoptionSpeed == 4`, 27.99 percent of pets) Brier `0.1735` with
10-bin ECE `0.0098` (Ridge probability; L2 logistic gives `0.1742` / `0.0208`).

### 5.3 Results

| Arm | Overall cov | Mean width | Worst tier (cov) | Tier spread |
|---|---:|---:|---|---:|
| `baseline_abs` (pooled) | 0.8991 | 3.1264 | `singleton` (0.8713) | 7.02 pp |
| `baseline_norm` (pooled, normalized) | 0.9001 | 3.0573 | `large` (0.8775) | 4.66 pp |
| `mondrian_tier` | 0.8974 | 3.1040 | `large` (0.8929) | 0.88 pp |
| `mondrian_tier_type_age` | 0.9018 | 3.1370 | `medium` (0.8988) | 0.58 pp |
| `mondrian_tier_photo_health` | 0.8978 | 3.1124 | `large` (0.8929) | 0.90 pp |
| `mondrian_adaptive` | 0.8986 | 3.0645 | `large` (0.8901) | 1.50 pp |

Headline: calibrating within each shelter-size tier (`mondrian_tier`) lifts worst-tier coverage
`0.8713 -> 0.8929` and cuts tier spread from 7.02 pp to 0.88 pp, while mean width (ordinal classes) tightens
from 3.1264 to `3.1040`. Adding pet type and age (`mondrian_tier_type_age`) reaches 0.8988 at a small width
cost. Every arm wraps the same base predictor, so these gains cost nothing in QWK, MAE or Brier score.

Triage queue (CRITICAL is the top 1,499 listings, HIGH the next 2,999, STANDARD the remaining 10,495; target is
`AdoptionSpeed == 4`): ranking by the conformal upper bound of `mondrian_tier` raises CRITICAL precision from
`0.5630` to `0.5784` and CRITICAL+HIGH recall from `0.5108` to `0.5197` compared with ranking by the point
estimate. These are out-of-fold evaluation figures on historical listings, not observed adoptions.

### 5.4 Robustness check

An independent offline blind review (Item 881, verdict `CLOSE_GO`) recomputed every headline metric from scratch.
It also ran a 24-feature ablation that removes every shelter-volume predictor: QWK moved only from 0.3061 to
0.3035, and `mondrian_tier` worst-tier coverage rose to 0.9009. The tier itself is computed from full-snapshot
listing counts because `train.csv` has no intake dates; in deployment an unseen first-time rescuer defaults
conservatively to the `singleton` tier.

## 6. Honest limitations

- `no_photo` subgroup: listings without a photo (n=323, about 2.15 percent of pets) stay below the 0.90 target
  in every arm. The best arm, `mondrian_tier_photo_health`, raises it from 0.8452 to `no_photo 0.8731`, which is
  still under target because each tier-by-photo calibration cell holds only about 16 pets per fold. The live
  `/v59_mondrian_triage/` page discloses this, and the practical fix is to prompt for at least one photo before
  triage.
- Accuracy: QWK `0.3061` is modest. AI Fur Good is a triage aid for prioritising human effort, not a
  leaderboard model and not a promise of adoption.
- Real-world impact: no shelter pilot has run. Shelter outcomes are `UNMEASURED_PENDING_PILOT`, real-phone
  checks of the pages are `NOT_YET_RUN`, and we report no adoption numbers, user numbers or quotes.
- Synthetic material: every listing, poster profile and person shown on the pages is `[simulated]`.
- Translation: Bahasa Melayu and Chinese text is `NEEDS_NATIVE_REVIEW`.
- Demo video: the narrated v5.6 video is on hold as `MP4_HOLD_PENDING_KOKORO`, with the related hold
  `HOLD_KOKORO_WEIGHTS_MISSING`, until the offline Kokoro-82M voice weights are available. This writeup links no
  video and claims no finished video.
- C-DEM-1 hold baseline `75/5`: the `MP4_HOLD_PENDING_KOKORO` notice appears 75 times and the
  `HOLD_KOKORO_WEIGHTS_MISSING` notice 5 times on the baseline-tracked paths, and v5.9 kept both counts unchanged.

## 7. Reproducibility

- Frozen v5.9 calibrator pack `PACK873`: `SHA256SUMS` prefix `643cf05f4aff`. Its `--eval` output (prefix
  `4dd9b9043f62`) was byte-identical across Python 3.9.6, 3.12.14 and 3.13.18 and is served verbatim at
  `/v59_mondrian_triage/mondrian_eval_snapshot.json`.
- Frozen v5.8 poster pack `PACK847`: `SHA256SUMS` prefix `1ec16ddd8acc`.
- Everything is pure Python standard library on CPU, offline, with zero GPU and zero paid services.
- This writeup is gated by a stdlib verifier that loads the frozen v5.6 judge kit (SHA-256 prefix
  `7b423561714a`) read-only and reuses its scanners for timing claims, quotes, unverified counts, URLs,
  personal data and train IDs, plus a 1,500-word cap.

## 8. Privacy and safety

The judge portal has no scripts, forms, fonts, images or third-party content. The v5.9 report publishes only
aggregate metrics, with no raw `PetID` or `RescuerID` string. The photo enhancer runs in the browser tab with zero
upload. Triage estimates are not a veterinary diagnosis.

## 9. Judge click path

Open `/v56_portal/`, follow "New in v5.8" to any poster card, then "New in v5.9" to the per-tier coverage chart
and the `no_photo` disclosure.

AI Fur Good does not decide which pets matter. It tries to tell a tired rescuer, honestly, where an extra hour of
effort is most likely to help, and how sure it is.
