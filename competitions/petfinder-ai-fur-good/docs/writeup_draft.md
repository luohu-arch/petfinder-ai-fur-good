# PetFinder.my - AI Fur Good: Shelter Listing Optimizer & Pure-Digital Micro-Sponsorship

> **License**: Writeup & documentation under **CC BY 4.0**; source code under **MIT**.
> **Compliance**: Uses official historical Kaggle PetFinder.my datasets only. Zero live scraping or automated requests to `petfinder.my`. Pure digital fundraising only (zero physical merchandise, printing, or shipping). All payment and sponsor-match hooks in the prototype are explicitly labeled `[SIMULATED PAYMENT HOOK -- Demo Mode]`.

---

## 1. Problem & Pure-Digital Product Thesis

Photogenic young pets are adopted within days, but older animals and sparse listings often wait past 30 days (`AdoptionSpeed` 3–4), draining shelter food, boarding and vet budgets.

**AI Fur Good** puts a leak-guarded, calibrated ML ensemble inside an ultra-low-cost static web app:

1. **Shelter Listing Optimizer**: scores a listing in the browser (`~134 KB` JSON, `$0` server inference), re-scores live on every edit, ranks fixes by real counterfactual model deltas, coaches rewrites in English/Malay/Chinese, and checks 1–5 local photos on a Canvas (never uploaded), recommending which to use as the cover.
2. **Pure-Digital Micro-Sponsorship**: turns high-urgency listings into shareable digital care milestones with transparent allocation and zero physical logistics.

---

## 2. Data Science & Modeling (30%)

### Framing & Anti-Leakage
- **Target**: `high_urgency = 1` when `AdoptionSpeed >= 3`.
- **Leakage guard**: BOM-safe schema validation; `PetID`, `Name`, `RescuerID`, `AdoptionSpeed` and `post_*`/`target_*`/`outcome_*` columns are stripped before any feature is computed.
- **Nested fold-safe CV**: every scaler, TF-IDF vocabulary, text model, GBDT, tree count, blend weight and Platt calibrator is fit inside each outer training fold (training-fold text logits come from an inner K-fold). We report both **Plain Stratified 5-fold** and **`RescuerID`-Grouped Stratified 5-fold** CV (5,595 rescuers; zero shared rescuers is asserted for every outer and inner split).

### v2 Features (all computable client-side)
1. **Tabular + domain interactions**: v1's 25 features plus age bucket × species, purebred flag, fee tiers, photo saturation, health-completeness fractions and description-length × photo ratios.
2. **Multilingual description NLP**: a deterministic tokenizer (Latin words + char 4-grams, CJK uni/bigrams, emoji) feeds a TF-IDF logistic model (top 2,500 terms; a term qualifies only if at least 25 distinct rescuers use it, a privacy floor). EN/MS/ZH cues cover vaccination, deworming, spay/neuter, house-training, personality, contact and medical mentions.
3. **Compact ensemble**: 189 depth-3 gradient-boosted trees (median GroupCV inner-CV choice) blended with a standardized logistic model (weight floored at 0.25; inner CV chose 0.25 and rejected Platt).
4. **Real photo quality**: each listing's first photo (EXIF-aware, area-averaged to 64 px) yields resolution, exposure, contrast, sharpness, edge and colour features; photo listings without an upload use training medians.

### Ablation (14,993 rows; 5-fold OOF, seed 42; public Kaggle Notebook Version 2, ~64 min (3,846 s log))

| Stage | Plain AUC | Plain Macro-F1 | Plain Brier | Plain ECE | Group AUC | Group Macro-F1 | Group Brier | Group ECE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v1 baseline (tabular logistic) | 0.6465 | 0.6077 | 0.2341 | 0.0085 | 0.6439 | 0.6051 | 0.2348 | 0.0089 |
| + tabular interactions | 0.6670 | 0.6215 | 0.2290 | 0.0036 | 0.6639 | 0.6200 | 0.2300 | 0.0053 |
| + description NLP | 0.6849 | 0.6361 | 0.2241 | 0.0066 | 0.6700 | 0.6232 | 0.2284 | 0.0072 |
| + GBDT + blend | 0.7041 | 0.6459 | 0.2184 | 0.0046 | 0.6858 | 0.6368 | 0.2240 | 0.0077 |
| **+ real photo quality (v2, shipped)** | **0.7074** | **0.6490** | **0.2175** | **0.0034** | **0.6894** | **0.6382** | **0.2231** | 0.0088 |

The majority-prior baseline scores `0.4999` AUC. **Image features**: the Kaggle run loaded 14,652 of 14,993 primary photos, adding `+0.0036` GroupCV AUC; its bundle (133,685 B) ships unchanged.

### v3: Gated Upgrades (honest outcome)
Every v3 change must hold paired, nested 5-fold `RescuerID`-grouped ROC-AUC and Brier, with ECE rising at most 0.002.
- **New EN/MS/ZH text families** (readiness cues such as child/pet-friendly, rescue story and medical need; style/specificity; language mix) are screened inside each training fold. On real `train.csv` the gate **rejected all three**: inner GroupCV AUC fell `0.0003–0.0023` and Brier rose. They stay out.
- **Multi-photo album** (`-1..-5.jpg`: max/mean sharpness, exposure, contrast, vibrancy, cover-vs-best gap, aspect consistency; Photo Count 0 keeps every photo feature at 0) and an optional **frozen MobileNetV3-Small/EfficientNet-B0 teacher** (local attached weights only; fold-local Scaler→PCA→logistic head; out-of-fold logits distilled into the GBDT+logistic student, so the browser holds no neural weights) need `train_images/`. They were not present locally (`local_train_images_present: false`, `vision_distill_enabled: false`), so **no real-image v3 numbers exist yet**; the notebook runs them on Kaggle once photos (and, for the teacher, a T4 plus weights) are attached.
- Because the local CSV-only v3 candidate (Plain `0.7048`, Group `0.6849`) is below the photo-trained v2.1 bundle, v2.1 stays deployed.

### Honest Error Analysis & Limitations
- **Rescuer generalization**: Plain→Group AUC drops `0.0180` for v2 vs `0.0026` for v1, mostly from the text model (`0.6849` → `0.6700`): rescuers reuse description templates. GroupCV is therefore the number we stand behind: **+0.0455 AUC over v1**.
- **Subgroups (GroupCV, v1 → v2 error)**: `speed_4` (n=4,197) `0.3531 → 0.2664`; `speed_3` (n=3,259) stays hardest at `0.5357 → 0.5253`. Dog AUC `0.6454 → 0.6920`, cat `0.6276 → 0.6751`. Weakness: `no_photo` listings (n=341) are under-predicted (mean `0.711` vs observed `0.7243`).
- **Calibration on unseen rescuers**: GroupCV ECE is `0.0088` (v1 `0.0089`), but per-fold ECE ranges `0.0093–0.0476` (pooled slope `1.07`, slightly under-confident): rescuer-specific text signal does not transfer.
- **Limits**: listing data misses local demand and foster networks; scores guide listing fixes and fundraising triage, never decisions about animals.

---

## 3. Impact, Viability & Anti-Abuse (30%)

- **Money Flow to Shelters**: supporters fund digital care milestones (`$12` vaccination micro-grant, `$25` sterilization voucher, `$40` senior care pool); in production, verified local payment rails route funds to registered shelters minus gateway fees. In this demo, all payment and `+15%` sponsor-match hooks are badged `[SIMULATED PAYMENT HOOK -- Demo Mode]`.
- **Donor & Sponsor Motivation**: transparent per-dollar allocation plus a shareable digital care card; sponsors see verifiable matching impact.
- **Bot & Abuse Prevention (Demo vs Production)**:
  1. *Zero Unbounded Inference Cost*: Client-side scoring prevents token-exhaustion attacks.
  2. *Edge-Designed Rule Set*: the browser demonstrates the **sliding-window** rate limiter, honeypot, duplicate-pledge check, high-amount flag (`>=$250`) and HTML sanitizer; production runs it on a free-tier edge worker (e.g., Cloudflare Workers + Turnstile, budgeted in Section 5) with signed payment webhooks.

---

## 4. Functionality & User Experience (20%)

- **Live, explainable editing**: every edit re-scores instantly; ranked tips show the risk change from re-scoring an edited copy.
- **Multilingual coach**: rewrite lines in the listing's language (care status built only from fields marked Yes, how-to-adopt steps, specifics prompts), each with its exact model delta and an "append" button.
- **Cover Photo Recommender**: 1–5 local photos become Canvas meters; each is re-scored as Photo #1 (Photo Count ≥ 1) to show which to promote and the expected lift. Nothing is uploaded.
- **Verified parity**: Python-vs-JS max difference `<= 1e-12` (observed `7.1e-15`) on scores, tips, rewrites and cover rankings across ASCII, CJK, Malay, emoji, Photo Count 0, single- and multi-photo inputs.
- **Defense in depth**: strict CSP (no `unsafe-inline`), fail-closed synthetic banner, input clamping, `file://` fallback and an in-app model card.

---

## 5. Operating Cost & Margin (10% — Budget Deployment Award Target)

Generated reproducibly by `src/cost_model.py` (`web/data/cost_summary.json`) at **1,000 MAU** (7,500 monthly inferences, simulated 2.5% conversion, `$12` avg pledge, `2.9% + $0.30` gateway fees applied to both donor and sponsor-match rails). The comparison includes an explicit **Edge Guard + Payment Webhook** line (`$0` at 1k MAU under free-tier Cloudflare Workers + Turnstile, scaling to `$5+/mo` paid plan above 5k MAU):

| Architecture | Hosting | Edge + Webhook | Inference | Total Infra | Donor-Only Margin (0% Match) | With-Match Margin (+15%) | Break-Even Donors |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Static-Cached Classical ML (Target)** | $1.50 | $0.00 | $0.00 | **$1.50** | **$282.30 (94.10%)** | **$325.69 (94.40%)** | **1** |
| Serverless Classical API | $12.00 | $0.00 | $0.19 | $12.19 | $271.61 (90.54%) | $315.01 (91.31%) | 2 |
| Low-Cost Multimodal LLM API (Sensitivity) | $6.00 | $0.00 | $4.36 | $10.36 | $273.44 (91.15%) | $316.84 (91.84%) | 1 |
| Premium Multimodal LLM Chain | $12.00 | $6.00 | $82.88 | $100.88 | $182.93 (60.98%) | $226.32 (65.60%) | 9 |

- **Budget Advantage**: **85.52%** cheaper than a Low-Cost LLM tier and **98.51%** cheaper than a Premium LLM chain at 1,000 MAU; at 50,000 MAU, **$40.00/mo** vs **$286.88/mo** and **$4,308.75/mo**.

---

## 6. Writeup & Demo Video (10%)

- **Live Testable Prototype**: https://luohu-arch.github.io/petfinder-ai-fur-good/
- **Public GitHub Repository (MIT)**: https://github.com/luohu-arch/petfinder-ai-fur-good
- **Public Kaggle Notebook**: https://www.kaggle.com/code/kaee0088/petfinder-my-ai-fur-good-classical-ml-dual-cv
- **Demo Video (<= 3 minutes)**: https://youtu.be/JlrDgPLC3Mo
- **Disclosure & Licensing**: Standard AI coding assistants were used for scaffolding, tests, and auditing under Kaggle's Reasonableness Standard; training runs reproducibly on free Kaggle resources (the optional v3 vision pass uses a free T4 GPU and publicly licensed pretrained weights attached as an input, disclosed in the notebook). Code is licensed under **MIT**; this Writeup and documentation are licensed under **CC BY 4.0**.
