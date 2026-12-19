# Architecture: PetFinder.my - AI Fur Good

> **Dual Target**: Main Track ($20k / $10k / $5k) + **$5,000 Budget Deployment Award**
> **License**: Documentation CC BY 4.0 | Code MIT

## 1. Product Thesis

Rescue shelters on PetFinder.my face an asymmetric adoption bottleneck: pets
that remain unadopted past 30 days (`AdoptionSpeed` 3 or 4 in historical
PetFinder.my data) absorb disproportionate shelter food, boarding, and medical
costs, yet often suffer from fixable listing gaps (sparse descriptions, missing
medical-readiness details, zero or low-clarity photos).

**AI Fur Good — Shelter Urgency & Digital Micro-Sponsorship Optimizer** embeds
a lightweight, interpretable classical ML model directly into an ultra-low-cost
pure-digital fundraising workflow:

1. **Predicts High-Urgency / Slow-Adoption Risk** from tabular attributes, text
   readability signals, and cheap photo-quality metrics.
2. **Generates an Actionable Listing Checklist** (deterministic feature-weight
   attributions -> concrete shelter tips such as adding vaccination status,
   shortening dense paragraphs, or uploading a brighter primary photo).
3. **Publishes a Pure-Digital Care-Goal Micro-Page** where donors fund digital
   care milestones (vaccination voucher, spay/neuter fund, 30-day shelter care
   pool) with transparent progress tracking and clearly labeled **simulated**
   donation and sponsor-matching hooks.

Zero physical merchandise, zero warehousing, zero shipping, and zero live
scraping of `petfinder.my`.

## 2. System Topology (Decoupled Offline ML + Static-Cached Web)

```text
+-------------------------------------------------------------------+
|  OFFLINE ML PLANE (Free Kaggle Notebook / Local Batch Pipeline)   |
|                                                                   |
|  data/raw/train.csv (Official Historical PetFinder.my Dataset)    |
|          |                                                        |
|          v                                                        |
|  [1] Schema Validator + Anti-Leakage Guard (strips IDs/targets)   |
|          |                                                        |
|          v                                                        |
|  [2] Deterministic Stratified K-Fold CV (fit scalers per fold)    |
|          |                                                        |
|          v                                                        |
|  [3] Lightweight Feature Engineering                              |
|      - Tabular (age, species, medical readiness, fee, photos)     |
|      - Text readability & CTA/medical cues (pure Python/regex)    |
|      - Cheap image quality (brightness, sharpness, aspect ratio)  |
|          |                                                        |
|          v                                                        |
|  [4] Regularized Classical Model + Baseline + Honest Error Audit  |
|          |                                                        |
|          v                                                        |
|  Compact Export: model_weights.json (<50 KB) + cached_scores.json |
+------------------------------+------------------------------------+
                               |
                      Static Build Artifact
                               |
                               v
+-------------------------------------------------------------------+
|  ONLINE PURE-DIGITAL WEB PROTOTYPE (Static CDN + Thin Guardrails) |
|                                                                   |
|  - Hosted on static CDN (e.g., Cloudflare Pages / GitHub Pages)   |
|  - Browser-side JS linear scoring using model_weights.json        |
|    + browser Canvas photo brightness/sharpness check              |
|    => $0 per-request LLM API cost; immune to token-bill attacks   |
|  - Pre-cached JSON cohort benchmarks served from edge cache       |
|  - Shelter Listing Optimizer -> Urgency Score + Top-3 Fix Tips    |
|  - Shareable Digital Care-Goal Micro-Page                         |
|    * Clearly labeled [SIMULATED] donation & sponsor-match hooks   |
|    * Transparent shelter payout breakdown (no physical goods)     |
|  - Anti-Abuse Layer (Edge / Client):                              |
|    * Per-IP / session token-bucket rate limiting                  |
|    * Strict input schema & payload size limits + honeypot field   |
|    * Simulated pledge velocity / duplicate-submission risk flags  |
+-------------------------------------------------------------------+
```

## 3. Why Classical + Static-Cached Wins Both Main Track & Budget Award

| Rubric Dimension | Design Choice | Direct Impact |
|---|---|---|
| **Data Science & Modeling (30%)** | Leak-guarded Stratified K-Fold CV, Majority Prior baseline comparison, ROC-AUC + Macro-F1 + Brier + ECE calibration + subgroup error analysis | Honest, reproducible modeling embedded directly in the user product |
| **Impact & Viability (30%)** | Digital care-goal micro-sponsorships (vaccination, sterilization, senior care) with shelter-directed allocation + anti-abuse controls | Clear value proposition for donors & sponsors without logistics overhead |
| **Functionality & UX (20%)** | Instant (<50 ms) client-side scoring on unseen shelter inputs, graceful handling of missing descriptions/photos, plain-language tips | Reliable interactive demo with zero cold-start latency |
| **Operating Cost & Margin (10%)** | Static CDN + <50 KB exported classical weights + pre-cached JSON cohort stats (`src/cost_model.py`) | ~$1.00–$2.50/month at 1,000 MAU (>95% net shelter margin vs expensive live LLM API chains) |
| **Writeup & Demo Video (10%)** | Deterministic reports generated directly from `model_pipeline.py` and `cost_model.py` | Every number in the <=1,500-word Writeup and <=3-min video is reproducible |

## 4. Target Definition & Feature Groups

- **Target (`high_urgency`)**:
  - `1` when historical `AdoptionSpeed in {3, 4}` (adopted after 31–90 days or unadopted after 100 days — highest need for listing improvement & digital care sponsorship).
  - `0` when historical `AdoptionSpeed in {0, 1, 2}` (adopted within 30 days).
- **Anti-Leakage Boundary**:
  - Identifiers (`PetID`, `Name`, `RescuerID`) and any target/outcome/post-adoption columns are blocked by `AntiLeakageGuard` before feature extraction.
  - All feature means/standard deviations are fit exclusively inside each CV training fold.
- **Interpretable Feature Families**:
  1. *Tabular Pet Signals*: species, log age, puppy/senior flags, mixed-breed indicator, adoption fee, group size, medical readiness composite (vaccinated + dewormed + sterilized), health needs flag, maturity size, video flag, photo count.
  2. *Text Readability & Content Signals*: character/word/sentence counts, average word & sentence lengths, readability heuristic, call-to-action cue, medical-detail cue, ALL-CAPS ratio, missing-description flag.
  3. *Cheap Image-Quality Signals*: brightness deviation from neutral exposure, sharpness score, aspect-ratio distortion, plus an explicit availability indicator so tabular-only rows degrade gracefully.

## 5. Anti-Abuse & Simulated Fundraising Guardrails

Because real fundraising platforms attract spam listings, automated bots, and
fraudulent donation loops, the Week-3 web prototype enforces:

1. **Zero Unbounded Compute**: Because inference runs client-side from static
   weights or against pre-cached JSON, bots cannot trigger paid LLM API bills.
2. **Rate Limiting & Payload Hygiene**: Token-bucket throttling per session/IP,
   strict field bounds (e.g., max bio length, finite numeric ranges), and
   invisible honeypot inputs to reject naive form bots.
3. **Simulated Pledge Anomaly Checks**: Rules flagging rapid repeated pledges,
   unrealistic single-pledge spikes, or duplicate listing text hashes for manual
   shelter review.
4. **Clear Simulation Banner**: Every payment button, receipt preview, and
   sponsor-match counter displays a visible `SIMULATED DEMO — NO REAL PAYMENT`
   badge.

## 6. 1,000-MAU Unit Economics Summary

Run `python3 competitions/petfinder-ai-fur-good/src/cost_model.py` to generate
exact Markdown or JSON tables comparing:

- **Static-Cached Classical ML (Target)**: static CDN + optional domain/KV cache
  + client-side linear inference (~$1–$2.50/month at 1,000 MAU).
- **Serverless Classical API (Mid-Tier Baseline)**: small managed container +
  storage (~$10–$15/month at 1,000 MAU).
- **Live Per-Request Multimodal LLM API Chain (Anti-Pattern)**: per-request
  vision + text token fees + managed rate-limit backend (~$45–$85+/month at
  1,000 MAU, scaling linearly with traffic and bot spikes).

## 7. Four-Week Delivery Roadmap

- **Week 1 (Complete in this foundation)**: Compliance guardrails, rules
  checklist, architecture, leak-guarded offline ML pipeline with synthetic
  verification fixture, 1,000-MAU cost-margin calculator, and full unit tests.
- **Week 2 (Once owner drops real `data/raw/train.csv`)**: Real historical EDA,
  RescuerID group-leakage check (`GroupKFold` sensitivity check vs Stratified
  K-Fold), lightweight image-quality extraction on historical training photos,
  feature ablation, and Kaggle public Notebook build.
- **Week 3**: Static web prototype (Shelter Listing Optimizer + Digital
  Care-Goal Micro-Pages + simulated donation/sponsor hooks + anti-abuse checks)
  using exported JSON weights from the Week-2 Kaggle Notebook.
- **Week 4**: Final <=1,500-word Writeup, <=3-minute YouTube demo video,
  cross-review audit (`prompts/cross-review.md`), secret/PII scan, and human
  submission before **2027-02-28 23:59 UTC**.
