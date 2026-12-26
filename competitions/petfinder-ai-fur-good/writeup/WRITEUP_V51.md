# AI Fur Good v5.1: helping Malaysian shelters act on long-wait listings

> Demo video: https://youtu.be/rQQIAKekwXc
> Live app: https://luohu-arch.github.io/petfinder-ai-fur-good/v51/ (v5 at `/v5/` and the v4.1 classic page at the site root stay live for rollback)
> Code: `luohu-arch/petfinder-ai-fur-good`, commit `bb04c28c3c21` (later commits are docs only) · MIT code, CC BY 4.0 text · academic entry
> Kaggle notebook (CPU, 0 GPU): https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro

## 1. Problem and who acts

Long waits are common: 4,197 of the 14,993 training listings (28%) were not adopted within 100 days. Volunteers have little time, so the tool shows which listings need help first and offers three next steps: fix the listing's biggest gaps, make an urgent poster, or draft a campaign for the shelter to review. Everything runs on the volunteer's own device.

## 2. Two targets, framed honestly

Our primary target is `AdoptionSpeed >= 3` (waits more than a month). The v5 teacher reaches AUC 0.7072 and the on-device students 0.7038 (batch) and 0.6954 (single listing), out-of-fold on 5 RescuerID-disjoint folds, CPU only. v5.1 ships these two heads byte-identical to v5.

v5.1 adds a second head for the extreme target `AdoptionSpeed == 4` (100+ days or not adopted), which some other entries report:

| `== 4` head (out-of-fold, rescuer-bootstrap CI95, 1,000 resamples) | AUC | Top-20% lift | Brier | ECE |
|---|---:|---:|---:|---:|
| With shelter-volume features (batch) | **0.7748** [0.7571, 0.7934] | 2.117x | 0.1630 | 0.0176 |
| Listing alone (single listing) | **0.7573** [0.7443, 0.7696] | 2.050x | 0.1675 | 0.0182 |
| Leave-one-state-out, Selangor (8,714 rows, 0 shared rescuers) | 0.7740 / 0.7434 | 2.212x / 2.091x | 0.1535 / 0.1630 | 0.038 / 0.063 |

These numbers are not comparable across targets, and the with- and without-shelter-volume variants answer different questions. Flagging the highest-risk 20% of listings captures 42.3% of all 100+ day waits (2.117 x 2,999 / 14,993). Our with-shelter AUC matches one public claim (0.773) within its interval but is not demonstrably better; the listing-only head is below it. Ranking transfers to an unseen state (Selangor), but calibration shifts there (ECE 0.038 / 0.063), which we show rather than hide.

## 3. Distillation and calibration (including what failed)

The on-device students are distilled from CPU gradient-boosted teachers, so the browser needs no server. For v5.1 we pre-registered a nested calibration step (Track A): an independent RescuerID-grouped calibration split inside every outer fold, choosing identity, temperature or Platt by cross-fitted log-loss with a 1-SE rule, with gates on slope and ECE. **It did not pass.** Every fold selected identity, the median outer slope was 1.169 (fold range 0.84–1.57) against a [0.92, 1.08] gate, and ECE was 0.0161 against a 0.010 gate and 0.0124 for v5. We therefore keep the v5 calibration on the `>= 3` heads and report the miss. A follow-up audit of nine more calibrators found none at or under 0.010 (best 0.0115; even a leaky oracle reached 0.0113), so the gate sits near the noise floor. The `== 4` heads use the nested rule's identity choice.

The Benchmarks tab shows a 10-bin reliability plot for the `== 4` batch head over all 14,993 out-of-fold predictions (Wilson 95% whiskers, slope and ECE in the caption, and a data table for screen readers), so judges can check calibration directly. Leakage checks: 0/5,595 rescuer IDs and 0/14,993 pet IDs in the bundle and fixtures, and 0 shared rescuers across every outer, calibration and held-out-state split.

## 4. Product

The app has four tabs (Single Listing, Studio, Impact, Batch) in English, Bahasa Melayu and Simplified Chinese. A zero-English-leakage check (L13) and a placeholder-parity check run on the merged 327-key string table and pass.

- **Urgent rescue alert.** A listing card shows two estimates: the chance of waiting more than a month and the chance of waiting 100+ days. Bands R0–R3 are pre-registered display thresholds (0.30 / 0.45 / 0.60) anchored to the 28% base rate, with a "near the boundary" note within ±0.02. R2 and R3 show a banner with an icon, text and a polite live region, so colour is never the only cue. The banner says this is a statistical estimate, not a judgement of the pet.
- **Before/after slider.** The photo enhancer has a drag and keyboard slider (5% steps, Home/End) drawn from two cached canvases.
- **Full breed list.** All 307 breeds (241 dog, 66 cat) are selectable, filtered by species and by typing. The 30 most common breeds (93.64% of listings) have Malay and Chinese names; the others keep their original English name in a labelled group.
- **Similar-text check.** In the Batch tab, a 64-bit SimHash over character 4-grams runs in a same-origin Web Worker and flags near-identical listing text. Same-poster pairs appear in grey as templates, for information only; other pairs appear in amber as "possible cross-listing or repost: check before sharing". Output lists row numbers and a group number only. Poster IDs are encoded on the main thread, never sent to the worker and never in the download.

## 5. Campaign tiers and impact ledger

For R1–R3 listings, a pure function suggests a draft campaign tier from the listing's own fields: spay/neuter if not sterilised, vaccination if not vaccinated, food support otherwise, and foster care for R3. Amounts are integer sen, labelled as illustrative estimates, and the shelter sets the real amount from a vet quote. Drafts are never published automatically and pass the v5 campaign rules C1–C7: demo badge and watermark, exact cost breakdown, no payment fields, a mandatory disclaimer and placeholder receipts only.

The impact ledger is an append-only, hash-chained list (schema `ledger_entry/1`) checked by eight rules L1–L8: integer sen; no payment or personal data; no invented invoices; verification only by a named role with a receipt hash; an "unfunded" line whenever spending exceeds reported donations; a visible chain head that exposes any edited entry; outcomes labelled as shelter-reported, never model success; and a "no shelter partner yet" banner. It exports a formula-safe CSV. We claim no partners: all entries shown are synthetic examples.

## 6. Cost and speed

Hosting on GitHub Pages costs $0; a paid CDN is estimated at $0.0847 per 1,000 monthly active users. Training and inference use 0 GPU hours. The v5.1 weights file is 249,087 bytes, within the 320 KB budget; the whole `/v51/` page, including every script it loads, is about 621 KB uncompressed and 210 KB gzip-compressed.

In headless Chrome on a loopback-only page (zero external requests), the similar-text Worker hashed 15,000 synthetic listings in a median of 119.8 ms (p95 133.8 ms, 21 runs) and the 14,993 real training descriptions in 131.1 ms (p95 134.5 ms), against a 200 ms target.

## 7. Reproducibility

A Kaggle CPU notebook rebuilds the v5 ablation, the v5.1 run and the four-head bundle. On the pinned runtime (Python 3.9.6, numpy 2.0.2, scipy 1.13.1, scikit-learn 1.6.1, threadpoolctl 3.7.0) it enforces AUCs within 5e-4 and the bundle SHA-256 (`bf84f90a4bc8`); on other runtimes it allows 2.5e-3 and prints a drift note instead of the SHA check. Every run asserts gains on 5/5 folds, 0 rescuer overlap, 0 IDs in the bundle and parity within 1e-4. JavaScript and Python agree within 5.0e-13 on 3,000 real held-out rows for all four heads. The SimHash has a Python twin that is bit-identical on Unicode 13 text.

## 8. Prize-track map

| Track | Why eligible | Evidence |
|---|---|---|
| Grand / overall | Full product with honest metrics | §2–§5 |
| Budget / low cost | 0 GPU, $0 hosting, model weights bundle (249 KB <= 320 KB) | §6 |
| Community / local impact | EN/BM/zh-Hans, Malaysian breeds, shelter ledger | §4–§5 |
| Responsible AI | Calibration plot, failed gate disclosed, neutral duplicate labels, IDs never exported | §3–§4 |
| Reproducibility / open | MIT and CC BY 4.0, CPU notebook, pinned hashes | §7 |

## 9. Limitations

- **Selection optimism.** Variants were compared on the same folds, so AUCs may be slightly optimistic. Track A's failure shows the gates are real.
- **Calibration.** The `== 4` head's ECE (0.0176) is above our 0.010 goal and shifts on an unseen state; the plot shows this.
- **Duplicate detection recall is modest.** On 2,000 injected perturbed copies, precision was 0.975 (Wilson 95% lower bound 0.966), but recall was 0.55 for a single typo and 0.24 for two Malay/English word swaps (macro 0.69). Exact reposts, added emoji, punctuation and phone-number changes are always caught.
- **Few real cross-poster duplicates.** In the training data, 2,852 near-identical pairs were found; 2,831 are same-poster templates and only 21 involve different posters. We report counts, not a rate, and present the feature as listing hygiene.
- **Speed.** Timings come from one 10-core desktop; slower phones will take longer, but the check runs off the main thread.
- **Language.** Malay and Chinese breed names and strings need native-speaker review. The video uses an offline synthetic voice, disclosed in the video.
- **Scope.** The app never handles money, and outcomes are self-reported by shelters.
