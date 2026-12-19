# PetFinder.my - AI Fur Good: Shelter Listing Optimizer & Pure-Digital Micro-Sponsorship

> **License**: Writeup & documentation under **CC BY 4.0**; source code under **MIT**.
> **Compliance**: Uses official historical Kaggle PetFinder.my datasets only. Zero live scraping or automated requests to `petfinder.my`. Pure digital fundraising only (zero physical merchandise, printing, or shipping). All payment and sponsor-match hooks in the prototype are explicitly labeled `[SIMULATED PAYMENT HOOK -- Demo Mode]`.

---

## 1. Problem & Pure-Digital Product Thesis

Shelters face a costly asymmetry: photogenic young pets are adopted within days, but older animals, pets needing care, and listings with sparse descriptions or few photos often wait past 30 days (`AdoptionSpeed` 3–4 in historical PetFinder.my data), draining food, boarding and vet budgets.

**AI Fur Good** puts a leak-guarded, calibrated ML ensemble inside an ultra-low-cost static web app:

1. **Shelter Listing Optimizer**: scores a listing in the browser (`~103 KB` JSON, `$0` server inference), re-scores live as fields and the description are edited, ranks concrete fixes by real counterfactual model deltas, and checks any local photo on a Canvas (never uploaded).
2. **Pure-Digital Micro-Sponsorship**: turns high-urgency listings into shareable digital care milestones (vaccination micro-grants, sterilization vouchers, senior-care pools) with transparent allocation and zero physical logistics.

---

## 2. Data Science & Modeling (30%)

### Framing & Anti-Leakage
- **Target**: `high_urgency = 1` when `AdoptionSpeed >= 3`.
- **Leakage guard**: BOM-safe schema validation; `PetID`, `Name`, `RescuerID`, `AdoptionSpeed` and `post_*`/`target_*`/`outcome_*` columns are stripped before any feature is computed.
- **Nested fold-safe CV**: every scaler, TF-IDF vocabulary/IDF/top-K pruning, text model, logistic model, GBDT, tree count, blend weight and Platt calibrator is fit inside each outer training fold. Training-fold text logits are produced out-of-fold by an inner K-fold using the same scheme. The tree count, blend and calibration use an inner holdout. We report both **Plain Stratified 5-fold** and **`RescuerID`-Grouped Stratified 5-fold** CV (5,595 rescuers; zero shared rescuers is asserted for every outer and inner split).

### v2 Features (all computable client-side)
1. **Tabular + domain interactions**: v1's 25 features plus age bucket × species, purebred flag, fee tier and fee per pet, photo saturation (`1-exp(-n/4)`) and photos per pet, health-completeness ("no"/"not sure" fractions), colour count, fur/size, and description-length × photo ratios.
2. **Multilingual description NLP**: a deterministic tokenizer (ASCII/Latin words + padded char 4-grams, CJK unigrams/bigrams, emoji) feeds a sublinear TF-IDF logistic model pruned to the top 2,500 terms. For privacy, a term qualifies only if listings from at least 25 distinct rescuers use it, which drops personal sign-offs and contact fragments. Substring cues cover EN/MS/ZH vaccination, deworming, spay/neuter, house-training, personality, contact readiness and medical mentions, rolled up into a care-completeness score. The Python and JS tokenizers produce identical tokens.
3. **Compact ensemble**: 87 depth-3 gradient-boosted trees (count = median GroupCV early-stopping point) blended with a standardized logistic model and Platt-calibrated. The holdout picked a GBDT-dominant blend; the logistic companion remains for transparent attributions.

### Ablation (Official Historical Dataset: 14,993 rows; 5-fold OOF, seed 42)

| Stage | Plain AUC | Plain Macro-F1 | Plain Brier | Plain ECE | Group AUC | Group Macro-F1 | Group Brier | Group ECE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v1 baseline (tabular logistic) | 0.6465 | 0.6077 | 0.2341 | 0.0085 | 0.6439 | 0.6051 | 0.2348 | 0.0089 |
| + tabular interactions | 0.6670 | 0.6215 | 0.2290 | 0.0036 | 0.6639 | 0.6202 | 0.2300 | 0.0054 |
| + description NLP | 0.6849 | 0.6362 | 0.2241 | 0.0067 | 0.6698 | 0.6226 | 0.2285 | 0.0072 |
| **+ GBDT + calibrated blend (v2)** | **0.7060** | **0.6471** | **0.2178** | **0.0016** | **0.6833** | **0.6351** | **0.2254** | 0.0219 |
| + real image-quality features | not run | | | | not run | | | |

Accuracy rises from `0.6084` to `0.6472` (Plain) and from `0.6058` to `0.6352` (Group). The majority-prior baseline scores `0.4999` AUC.

**Image-feature status (`image_features_trained: false`)**: historical `train_images/` were not available locally (`local_train_images_present: false`), so no photo weights were trained or claimed. The Pillow photo-quality extractor matches the browser Canvas exactly (unit-tested), and the public Kaggle notebook enables it automatically when `/kaggle/input/petfinder-adoption-prediction/train_images/` is attached (`image_features_trained=True`). Until then, browser photo meters are labelled heuristic coaching and never move the probability.

### Honest Error Analysis & Limitations
- **Rescuer generalization**: Plain→Group AUC drops `0.0227` for v2 vs `0.0026` for v1. Most of the gap comes from the text model (`0.6849` → `0.6698`), because rescuers reuse description templates. GroupCV is therefore the number we stand behind: **+0.0394 AUC over v1**.
- **Subgroups (GroupCV, v1 → v2 error)**: `speed_4` (unadopted at 100 days, n=4,197) `0.3531 → 0.2669`; `speed_3` (31–90 days, n=3,259) remains the hardest boundary at `0.5357 → 0.5180`. Dogs: AUC `0.6454 → 0.6855`; cats: `0.6276 → 0.6685`. Weakness: on `no_photo` listings (n=341, observed slow rate `0.7243`) v2 under-predicts (mean `0.667`) and its error rises slightly (`0.2669 → 0.2815`). Group ECE (`0.0219`) is also looser than v1's.
- **Limits**: listing data cannot capture foot traffic, local breed demand or foster networks. Scores guide listing improvement and fundraising triage, not decisions about animals.

---

## 3. Impact, Viability & Anti-Abuse (30%)

- **Money Flow to Shelters**: Supporters fund concrete digital care milestones (`$12` vaccination micro-grant, `$25` sterilization voucher, `$40` senior care pool). In production, verified local payment rails route funds directly to registered shelters minus gateway fees and negligible static hosting. In this demo, all payment and `+15%` sponsor-match hooks are visibly badged `[SIMULATED PAYMENT HOOK -- Demo Mode]`.
- **Donor & Sponsor Motivation**: Donors get transparent per-dollar shelter allocation (charging gateway fees on both donor pledges and sponsor-matched funds) plus a shareable digital care card; community sponsors gain verifiable matching impact on high-urgency pets.
- **Bot & Abuse Prevention (Demo vs Production)**:
  1. *Zero Unbounded Inference Cost*: Client-side scoring prevents token-exhaustion attacks.
  2. *Edge-Designed Rule Set*: The browser `AntiAbuseGuard` interactively demonstrates the **sliding-window** rate limiter, hidden honeypot trap, duplicate pledge fingerprint check, high-amount anomaly flag (`>=$250`), and HTML/script sanitizer. Because browser memory is not server enforcement, production runs this exact rule set on a free-tier edge worker (e.g., Cloudflare Workers + Turnstile per-IP protection, explicitly budgeted in Section 5) alongside payment webhook signature verification.

---

## 4. Functionality & User Experience (20%)

- **Live, explainable editing**: every field and description edit re-scores instantly. Ranked tips show the estimated risk change from re-scoring an edited copy (e.g. state vaccination/sterilization status, add a multi-line care description, add photos/video, adjust the fee tier).
- **Private photo coaching**: any local photo is downsampled on a Canvas in milliseconds into resolution, aspect, exposure, contrast range, Laplacian sharpness, Sobel edge and centre-vibrancy meters with retake tips. Nothing is uploaded.
- **Verified parity**: Node-vs-Python tests enforce `max_abs_diff < 1e-6` (observed `~4e-16`) on tokens, care cues, text logits, tree sums, calibrated probabilities, counterfactual deltas and image metrics, across ASCII, Chinese, Malay, accented and emoji text.
- **Defense in depth**: strict Content-Security-Policy, fail-closed synthetic-weights banner, input clamping, `file://` fallback bundle, and an in-app model card with the ablation and GroupCV honesty metrics.

---

## 5. Operating Cost & Margin (10% — Budget Deployment Award Target)

Generated reproducibly by `src/cost_model.py` (`web/data/cost_summary.json`) at **1,000 MAU** (7,500 monthly inferences, simulated 2.5% conversion, `$12` avg pledge, `2.9% + $0.30` gateway fees applied to both donor and sponsor-match rails). The comparison includes an explicit **Edge Guard + Payment Webhook** line (`$0` at 1k MAU under free-tier Cloudflare Workers + Turnstile, scaling to `$5+/mo` paid plan above 5k MAU):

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
