# PetFinder.my - AI Fur Good: Shelter Listing Optimizer & Pure-Digital Micro-Sponsorship

> **License**: Writeup & documentation under **CC BY 4.0**; source code under **MIT**.
> **Compliance**: Uses official historical Kaggle PetFinder.my datasets only. Zero live scraping or automated requests to `petfinder.my`. Pure digital fundraising only (zero physical merchandise, printing, or shipping). All payment and sponsor-match hooks in the prototype are explicitly labeled `[SIMULATED PAYMENT HOOK -- Demo Mode]`.

---

## 1. Problem & Pure-Digital Product Thesis

Animal rescue shelters face a costly asymmetry: while photogenic young pets are often adopted within days, older animals, pets needing minor medical care, and listings with sparse descriptions or missing photos frequently wait past 30 days (`AdoptionSpeed` 3 or 4 in historical PetFinder.my data). Extended shelter stays drain food, boarding, and veterinary budgets.

**AI Fur Good** embeds a lightweight, leak-guarded classical ML model directly into an ultra-low-cost static web application:

1. **Shelter Listing Optimizer**: Scores unseen pet listings entirely in the user's browser (`<50 KB` exported weights, `$0` server inference cost), explains which listing attributes drive slow-adoption urgency, and generates actionable copy and photo-readiness fixes.
2. **Pure-Digital Micro-Sponsorship**: Turns high-urgency listings into shareable digital care milestones (vaccination micro-grants, sterilization vouchers, 30-day senior care pools) with transparent cost-to-shelter allocation and zero physical logistics.

---

## 2. Data Science & Modeling (30%)

### Problem Framing & Anti-Leakage Controls
- **Target**: Binary `high_urgency = 1` when historical `AdoptionSpeed >= 3` (adopted after 31–90 days or unadopted at 100 days), `0` for `AdoptionSpeed <= 2`.
- **Leakage Guard (`AntiLeakageGuard`)**: Validates the historical schema (BOM-safe `utf-8-sig`) and strips identifiers, targets, and post-outcome fields (`PetID`, `Name`, `RescuerID`, `AdoptionSpeed`, and `post_*`/`target_*`/`outcome_*` patterns) before feature extraction.
- **Image-Feature Safety (`image_features_trained`)**: When training on tabular-only historical `train.csv` (no image-metric columns), the pipeline automatically drops `img_*` and `has_image_metrics` from the exported model (`image_features_trained: false`) so UI sliders and local Canvas checks act strictly as an advisory checklist and produce `0.0` change in predicted probability.
- **Dual Validation Protocol**: Every run reports BOTH deterministic 5-fold **Plain Stratified K-Fold** AND **`RescuerID`-Grouped Stratified K-Fold** (`stratified_group_kfold_indices`, zero rescuer overlap between train and validation, keeping `RescuerID` strictly excluded from features). Feature scalers (`FeaturePreprocessor`) and baseline priors are fit strictly inside each training fold. Selecting `l2` on OOF Brier score introduces mild optimistic bias and is disclosed in the Notebook.

### Interpretable Feature Families
1. **Tabular Pet Attributes (15)**: species, log age, puppy/kitten and senior flags, mixed-breed indicator, gender, size, medical readiness composite (vaccinated + dewormed + sterilized), health-care flag, log adoption fee, free flag, group size, video flag, log photo count, zero-photo flag.
2. **ASCII-Normalized Text Readability & Content (10)**: Unicode code-point character count, ASCII word/sentence counts, average word/sentence lengths, bounded readability proxy, call-to-action cue, medical-detail cue, ASCII ALL-CAPS ratio, missing-description flag.
3. **Optional Image Quality (4, only active when pre-extracted training image metrics exist)**: exposure brightness deviation, sharpness, aspect distortion, availability indicator.

### Out-of-Fold Validation vs Baseline (Official Historical Dataset: 14,993 rows, 5,595 rescuers)
Trained on the official historical PetFinder.my `train.csv` (25 leak-guarded tabular + ASCII text features; `image_features_trained: false`, `l2=1.0`, `seed=42`):

| Metric (5-Fold OOF) | Majority Prior Baseline | L2 Logistic (Plain Stratified) | L2 Logistic (`RescuerID`-Grouped) |
|---|---:|---:|---:|
| Accuracy | 0.5027 | 0.6084 (+0.1057) | 0.6058 (+0.1031) |
| Macro-F1 | 0.3345 | 0.6077 (+0.2732) | 0.6051 (+0.2706) |
| ROC-AUC | 0.4999 | 0.6465 (+0.1466) | 0.6439 (+0.1440) |
| Brier Score (lower is better) | 0.2500 | 0.2341 (-0.0159) | 0.2348 (-0.0152) |
| Calibration ECE (lower is better) | 0.0000 | 0.0085 | 0.0089 |

### Honest Error Analysis & Limitations
- **Generalization & Calibration**: Grouping CV strictly by `RescuerID` (5,595 unique rescuers, zero train/val overlap) reduces ROC-AUC by only `0.0026` (`0.6465` to `0.6439`) and Macro-F1 by `0.0026` (`0.6077` to `0.6051`), confirming the 25-feature linear model generalizes stably to unseen shelters rather than memorizing rescuer templates. Overall calibration error is tight (`ECE = 0.0085`).
- **Subgroup Diagnostics (OOF)**: Across all five slices, the highest-error bucket is `speed_3` (adopted in 31–90 days, `n=3,259`, error `0.5361`, mean prob `0.4966`), reflecting genuine boundary ambiguity near the 30-day threshold vs `speed_2` (`n=4,037`, error `0.3748`). Extreme slow-adoption listings (`speed_4`, unadopted at 100 days, `n=4,197`) achieve lower error (`0.3488`), and zero-photo listings (`no_photo`, `n=341`) show `72.43%` observed urgency matched closely by `72.43%` mean predicted probability (`0.2698` error). By age, `senior` pets (`n=591`, error `0.4061`) are slightly harder than `adult` (`0.3890`) and `puppy_or_kitten` (`0.3918`). Top risk drivers are `age_months_log` (`+0.4125`), `is_mixed_breed` (`+0.2306`), `quantity_log` (`+0.1676`), and `has_no_photo` (`+0.1417`); longer descriptions (`desc_word_count_log`, `-0.1016`) reduce risk.
- **Known Limitations**: Tabular and lightweight text features cannot observe offline shelter foot traffic, local breed demand, or foster networks, explaining the `0.6465` ROC-AUC ceiling; outputs serve strictly as listing-improvement and fundraising triage guidance.

---

## 3. Impact, Viability & Anti-Abuse (30%)

- **Money Flow to Shelters**: Supporters fund concrete digital care milestones (`$12` vaccination micro-grant, `$25` sterilization voucher, `$40` senior care pool). In production, verified local payment rails route funds directly to registered shelters minus gateway fees and negligible static hosting. In this demo, all payment and `+15%` sponsor-match hooks are visibly badged `[SIMULATED PAYMENT HOOK -- Demo Mode]`.
- **Donor & Sponsor Motivation**: Donors get transparent per-dollar shelter allocation (charging gateway fees on both donor pledges and sponsor-matched funds) plus a shareable digital care card; community sponsors gain verifiable matching impact on high-urgency pets.
- **Bot & Abuse Prevention (Demo vs Production)**:
  1. *Zero Unbounded Inference Cost*: Client-side scoring prevents token-exhaustion attacks.
  2. *Edge-Designed Rule Set*: The browser `AntiAbuseGuard` interactively demonstrates the **sliding-window** rate limiter, hidden honeypot trap, duplicate pledge fingerprint check, high-amount anomaly flag (`>=$250`), and HTML/script sanitizer. Because browser memory is not server enforcement, production runs this exact rule set on a free-tier edge worker (e.g., Cloudflare Workers + Turnstile per-IP protection, explicitly budgeted in Section 5) alongside payment webhook signature verification.

---

## 4. Functionality & User Experience (20%)

- **Verified Python-vs-JS Parity**: `web/app.js` executes exported weights (`<50 KB`) locally in `<50 ms`. Automated Node-vs-Python parity tests enforce `max_abs_diff <= 1e-6` across ASCII, Chinese (`"ADOPT中文"`, `"healthy狗"`), Malay, accented (`"adoptá"`), and emoji (`"short 🐶🐶🐶🐶🐶"`) listings, plus missing fields.
- **Defense-in-Depth UX**: Includes a strict Content-Security-Policy meta tag, input validation/clamping on blank numeric fields, fail-closed synthetic-weights banners/pills, an optional local browser `<canvas>` photo analyzer (advisory-only when `image_features_trained: false`), and graceful `file://` fallback.

---

## 5. Operating Cost & Margin (10% — Budget Deployment Award Target)

Generated reproducibly by `src/cost_model.py` (`web/data/cost_summary.json`) at **1,000 MAU** (7,500 monthly inferences, simulated 2.5% conversion, `$12` avg pledge, `2.9% + $0.30` gateway fees applied to both donor and sponsor-match rails). Like-for-like comparison includes an explicit **Edge Guard + Payment Webhook** line (`$0` at 1k MAU under free-tier Cloudflare Workers + Turnstile, scaling to `$5+/mo` paid plan above 5k MAU):

| Architecture | Hosting | Edge + Webhook | Inference | Total Infra | Donor-Only Margin (0% Match) | With-Match Margin (+15%) | Break-Even Donors |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Static-Cached Classical ML (Target)** | $1.50 | $0.00 | $0.00 | **$1.50** | **$282.30 (94.10%)** | **$325.69 (94.40%)** | **1** |
| Serverless Classical API | $12.00 | $0.00 | $0.19 | $12.19 | $271.61 (90.54%) | $315.01 (91.31%) | 2 |
| Low-Cost Multimodal LLM API (Sensitivity) | $6.00 | $0.00 | $4.36 | $10.36 | $273.44 (91.15%) | $316.84 (91.84%) | 1 |
| Premium Multimodal LLM Chain | $12.00 | $6.00 | $82.88 | $100.88 | $182.93 (60.98%) | $226.32 (65.60%) | 9 |

- **Budget Advantage**: Static-cached classical ML saves **85.52% (`$8.86/mo`) vs a Low-Cost LLM tier** and **98.51% (`$99.38/mo`) vs a Premium LLM chain** at 1,000 MAU.
- **Scale Resilience (Incl. Paid Edge Plan >5k MAU)**: At 50,000 MAU, static classical infra is **$40.00/mo** vs **$286.88/mo** (Low-Cost LLM) and **$4,308.75/mo** (Premium LLM).

---

## 6. Writeup & Demo Video (10%)

- **Live Testable Prototype**: https://luohu-arch.github.io/petfinder-ai-fur-good/
- **Public GitHub Repository (MIT)**: https://github.com/luohu-arch/petfinder-ai-fur-good
- **Public Kaggle Notebook**: https://www.kaggle.com/code/kaee0088/petfinder-my-ai-fur-good-classical-ml-dual-cv
- **Demo Video (<= 3 minutes)**: https://youtu.be/JlrDgPLC3Mo
- **Disclosure & Licensing**: Standard AI coding assistants were used for scaffolding, tests, and auditing under Kaggle's Reasonableness Standard; all training and evaluation run reproducibly on free Kaggle CPU resources. Code is licensed under **MIT**; this Writeup and documentation are licensed under **CC BY 4.0**.
