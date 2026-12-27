# AI Fur Good v5.2.1 (draft): helping Malaysian shelters act on long-wait listings

> Draft for a reviewed v5.2.1 docs release. The v5.2 Writeup in the repository (`97dedcfb770a`) is unchanged.
> Demo video: [[PENDING_V521_VIDEO_URL]]
> Live app: https://luohu-arch.github.io/petfinder-ai-fur-good/v52/ (`/v51/` stays live for rollback)
> Code: `luohu-arch/petfinder-ai-fur-good`, commit `[[PENDING_V521_CODE_COMMIT]]` (model bundle `bf84f90a4bc8` unchanged since v5.1 `bb04c28c3c21`) · MIT code, CC BY 4.0 text · academic entry
> Kaggle notebook (CPU, 0 GPU, rebuilds the bundle): https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro

## 1. Flag the top 20%, catch 42.3% of 100+ day waits

Long waits are common: 4,197 of the 14,993 training listings (28%) were not adopted within 100 days. If a volunteer ranks listings by our batch estimate and works on the top 20% first, that group holds 42.3% of all 100+ day waits (2.117 x 2,999 / 14,993), about twice what a random 20% would hold. For each flagged listing the app offers three next steps: fix the listing's biggest gaps, make an urgent poster, or draft a campaign for the shelter to review. Everything runs on the volunteer's own device.

## 2. One listing, before and after

An illustrative composite, not a real pet or shelter outcome: a synthetic adult dog with one photo and a three-word description opens in band R3 (61% chance of a 100+ day wait). With three photos and a fuller, accurate description it drops to 53% (R2), still flagged, and the app drafts a watermarked spay/neuter campaign (RM250, illustrative). The model counts photos and never sees pixels, so we claim no effect from photo edits.

## 3. Models and validation

The primary target is `AdoptionSpeed >= 3` (waits over a month). The v5 teacher reaches AUC 0.7072 and the on-device students 0.7038 (batch) and 0.6954 (single listing), out-of-fold on 5 RescuerID-disjoint folds, CPU only. A second head covers `AdoptionSpeed == 4` (100+ days or not adopted):

| `== 4` head (out-of-fold, rescuer-bootstrap CI95, 1,000 resamples) | AUC | Top-20% lift | Brier | ECE |
|---|---:|---:|---:|---:|
| With shelter-volume features (batch) | **0.7748** [0.7571, 0.7934] | 2.117x | 0.1630 | 0.0176 |
| Listing alone (single listing) | **0.7573** [0.7443, 0.7696] | 2.050x | 0.1675 | 0.0182 |
| Leave-one-state-out, Selangor (8,714 rows, 0 shared rescuers) | 0.7740 / 0.7434 | 2.212x / 2.091x | 0.1535 / 0.1630 | 0.038 / 0.063 |

The with-shelter AUC matches one public claim (0.773) within its interval but is not demonstrably better; the listing-only head is below it. Ranking transfers to an unseen state, but calibration shifts there, which we show rather than hide.

Students are distilled from CPU gradient-boosted teachers, so no server is needed. A 10-bin reliability plot covers all 14,993 out-of-fold predictions. Leakage checks: 0/5,595 rescuer IDs and 0/14,993 pet IDs in the bundle and fixtures, and 0 shared rescuers across every split.

## 4. Tried and held back

| Attempt | Pre-registered rule | Result | Shipped? |
|---|---|---|---|
| Track A nested calibration | Median outer slope in [0.92, 1.08] and ECE at most 0.010 | Every fold chose identity; slope 1.169, ECE 0.0161 (v5: 0.0124) | No; v5 calibration kept |
| v5.3 GroupCV boost | Teacher and student each beat v5 on at least 4 of 5 folds | Teacher 4/5, student 2/5 (`HOLD_CV_GATE`) | No; 0 export bytes |
| v5.3.1 student-aligned teacher | Student beats v5 on at least 4 of 5 folds | 3/5 on both pre-registered splits (seeds 42 and 20261227) (`HOLD_V531_GATE`) | No; 0 export bytes |

Nine other calibrators also missed 0.010 (best 0.0115). The bundle (`bf84f90a4bc8`) is byte-identical to v5.1.

## 5. Product

Five tabs (Single Listing, Studio, Impact, Batch, Evidence) in English, Bahasa Melayu and Simplified Chinese, from a 402-key string table with zero-English-leakage and placeholder-parity checks.

- **Urgent rescue alert.** Bands R0–R3 are pre-registered display thresholds (0.30 / 0.45 / 0.60) anchored to the 28% base rate. R2 and R3 show a banner with an icon, text and a polite live region, never colour alone, saying this is a statistical estimate, not a judgement of the pet.
- **Judge evidence tab.** Twelve rows quote each headline number from the shipped engine constants. Live checks recompute the bundle SHA-256 and count requests to other websites (0).
- **Offline copy (opt-in).** One tap saves the app's 28 files; one tap removes them.
- **Accessibility.** Keyboard tabs, focus rings at least 6.65:1, 44 px targets, reduced-motion and forced-colours support. All 307 breeds are selectable.
- **Similar-text check.** A 64-bit SimHash Web Worker flags near-identical text ("check before sharing"). Poster IDs never reach the worker or the download.

## 6. Campaigns, ledger and how we would measure impact

For R1–R3 listings, a pure function suggests a draft campaign tier from the listing's own fields (spay/neuter, vaccination, food support, foster care for R3). Amounts are integer sen, labelled as illustrative; the shelter sets the real amount from a vet quote. Drafts are never published automatically.

The impact ledger is append-only and hash-chained, checked by eight rules (L1–L8): no payment or personal data, receipts verified by a named role, an "unfunded" line when spending exceeds donations, and outcomes labelled as shelter-reported. It exports a formula-safe CSV.

**Pilot protocol (pre-registered, not yet run).** A consenting shelter flags each week's R2/R3 listings. The tool is switched on in a stepped rollout across weeks, so earlier weeks are the comparison. The primary metric is days to adoption, shelter-reported and labelled as such. No personal data leaves the shelter; only weekly counts are shared. We claim no partners: every entry shown is synthetic.

## 7. Cost, speed and reproducibility

Single cost source: `web/data/cost_summary.json`, per 1,000 monthly active users (MAU):

| Hosting line (1,000 MAU, one month) | USD |
|---|---:|
| GitHub Pages (live today) | 0 |
| Paid CDN ($0.0847 per 1,000 monthly users) | 0.0847 |
| `cost_summary.json` conservative budget line | 1.50 |

The margin in section 8 uses the conservative $1.50 budget line, so real hosting can only cost less. Training and inference use 0 GPU hours. The weights file is 249,087 bytes; the offline copy is about 666 KB. In headless Chrome on one desktop, the similar-text Worker hashed 15,000 synthetic listings in a median of 119.8 ms (target 200 ms).

The Kaggle CPU notebook rebuilds the v5 ablation, the v5.1 run and the four-head bundle, enforcing AUCs within 5e-4, the bundle SHA-256, 0 rescuer overlap and JavaScript/Python parity on 3,000 held-out rows.

## 8. Money flow and abuse controls

| Step | What happens | Status |
|---|---|---|
| Donor gives | Pays on the shelter's own existing payment page linked from the poster; money never passes through the app | Real; app holds no money |
| Sponsor match | A sponsor adds 15% on top of donations | [simulated] |
| 1,000 MAU, one month | 25 donors x $12 = $300 gross, $16.20 fees, $1.50 hosting: $282.30 net to shelters (94.1% margin); break-even at 1 donor. With the match: $325.69 net (94.4%) | [simulated] |
| Campaign abuse | Campaign rules C1–C7: demo watermark, exact cost breakdown, mandatory disclaimer, no payment fields | Shipped |
| Duplicate and link abuse | Similar-text duplicate flag; QR plate and WhatsApp link carry text only, no payment payload | Shipped |

Donors give for a named pet and a costed need; sponsors get a matched, auditable campaign. Every money figure is a [simulated] assumption from `cost_summary.json`; no donation has been processed. Screenshot `04_anti_abuse_audit.png` shows the controls.

## 9. Award map

| Award | Why eligible | Evidence |
|---|---|---|
| Main | Full product with honest metrics | §1–§8 |
| Budget Deployment | 0 GPU, $0 hosting today, 249 KB bundle, 94.1% simulated margin at the $1.50 line | §7–§8 |
| Community Engagement | EN/BM/zh-Hans, Malaysian breeds, offline copy, shelter ledger, pilot plan | §5–§6 |
| Premium Feature Award | Sponsor card: shipped `rm_sponsorship` poster (progress bar, demo watermark, three languages, text-only WhatsApp link); sponsor match [simulated], cost model only | §6, §8 |

## 10. Limitations

- **Selection optimism.** Variants were compared on the same folds, so AUCs may be slightly optimistic.
- **Calibration.** The `== 4` head's ECE (0.0176) is above our 0.010 goal and shifts on an unseen state; the plot shows this.
- **Duplicate recall is modest.** On 2,000 injected copies, precision was 0.975, but recall was 0.55 for one typo and 0.24 for two word swaps.
- **Speed and phones.** Timings come from one desktop; layouts were checked offline, not on a real phone.
- **Offline copy.** It needs one online visit first, and a browser may clear it when storage runs low.
- **Language.** Malay and Chinese strings need native-speaker review. The video narration is an offline synthetic voice (Kokoro-82M, Apache-2.0), disclosed in the video.
- **Evidence.** All examples are synthetic. No real shelter outcome exists yet; the pilot above is how we would get one.
- **Scope.** The app never handles money, and outcomes are self-reported by shelters.
