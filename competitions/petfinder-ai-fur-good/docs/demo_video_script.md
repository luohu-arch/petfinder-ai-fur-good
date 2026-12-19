# Demo Video Script: PetFinder.my - AI Fur Good (Target Runtime: 2:45 / <= 3:00)

> **Format**: Clean 1080p screen recording + clear voiceover (no flashy transitions required; clarity and verifiable live inputs prioritized per rubric).
> **Pre-recording check**: Ensure `web/data/model_weights.json` is exported from real official Kaggle historical `train.csv` (so the synthetic warning banner is gone), and ensure zero personal notifications, secrets, or local home paths appear on screen.

---

## Scene 1 — Problem & Dual-Track Solution (`0:00 – 0:25`, 25s)

- **Visual**: Open live static web app (`web/index.html`) showing the header badges (`Static CDN Target: $1.50 / 1,000 MAU`, `Zero Server Inference Calls`, `Pure Digital Only`, `[SIMULATED PAYMENT HOOK -- Demo Mode]`).
- **Voiceover**:
  > "Hi, this is AI Fur Good—an ultra-low-cost shelter listing optimizer and pure-digital micro-sponsorship tool built for PetFinder.my. Slow-adopted pets drain shelter budgets, yet many suffer from fixable gaps like missing medical details, brief descriptions, or poor photos. Our prototype runs a trained classical ML model directly in the browser with zero server inference cost, targeting both the Main Track and the Budget Deployment Award."

## Scene 2 — Live Unseen-Input Scoring & Explainability (`0:25 – 1:10`, 45s)

- **Visual**:
  1. Click **Load Sparse High-Urgency Case** (senior dog, 0 photos, short ALL-CAPS description `URGENT FREE DOG`). Point to **High Urgency** badge, red feature-contribution bars (`has_no_photo`, `health_needs_care`, `desc_is_missing`), and the 4-item shelter checklist.
  2. Live edit the unseen input: change Photo Count from `0` to `4`, select a sample local pet photo via the in-browser Canvas analyzer (highlight that the photo never leaves the browser), set Vaccinated/Dewormed/Sterilized to `Yes`, and type a clear 45-word bio with a care call to action.
  3. Watch the predicted urgency probability drop instantaneously (`<50 ms locally, $0.00 server cost`) and the explanation bars flip green.
- **Voiceover**:
  > "Here is a sparse listing with zero photos and a three-word bio. Client-side inference scores it as High Urgency in under a millisecond, highlighting exactly which attributes drive risk and giving the shelter a concrete checklist. Now watch as we update the listing live—adding photos, running our local browser canvas brightness and sharpness check without uploading any files, confirming vaccinations, and writing a clear bio. The urgency risk drops immediately, with zero backend API calls."

## Scene 3 — Pure-Digital Micro-Sponsorship & Anti-Abuse Stress Test (`1:10 – 1:50`, 40s)

- **Visual**:
  1. Scroll to **Section 2 (Pure-Digital Care Micro-Sponsorship)**. Select `Vaccination & Deworming ($12)` and click **Simulate Digital Care Pledge**. Point out the `[SIMULATED PAYMENT HOOK]` badge, updated digital care progress bar, and transparent shelter allocation table (`~94.9%` net direct to shelter care, zero physical merch or shipping).
  2. Move to **Section 3 (Built-In Anti-Abuse & Bot Protection)**. Click **Test Honeypot Bot**, **Test Duplicate Pledge**, **Test XSS Sanitization**, and **Test Burst Flood (5x)** in sequence, showing the real-time `[BLOCKED]` and `[FLAGGED]` entries in the live audit log.
- **Voiceover**:
  > "For urgent pets, shelters publish pure-digital care milestones—such as vaccination or sterilization funds—with zero physical merchandise or shipping overhead. Every payment hook in this demo is clearly labeled as simulated, showing the transparent net share reaching the shelter. Next, let us stress-test anti-abuse protection: our hidden honeypot blocks bots, duplicate fingerprints are rejected, script tags are sanitized, and a rapid burst hits the sliding-window rate limit—all without triggering paid API bills."

## Scene 4 — Reproducible Kaggle Notebook & Error Analysis (`1:50 – 2:20`, 30s)

- **Visual**: Switch to the public Kaggle Notebook (`petfinder_ai_fur_good_pipeline.ipynb`), briefly scrolling through:
  - `AntiLeakageGuard` & 5-fold Stratified CV cell
  - Majority Prior Baseline vs L2 Classical Logistic metrics table (ROC-AUC, Macro-F1, Brier, ECE)
  - Subgroup error analysis table (honest breakdown across photo presence, age group, and `AdoptionSpeed` buckets)
  - `model_weights.json` export cell (`<50 KB` artifact) and Python-vs-JS parity check (`0.000000` diff).
- **Voiceover**:
  > "Everything in the web app comes directly from our runnable public Kaggle Notebook on official historical PetFinder.my data—with zero live scraping of petfinder.my. We enforce strict anti-leakage guards and fold-isolated scaling across five-fold Stratified CV, benchmark against a majority-prior baseline, report honest subgroup error rates, and export compact JSON weights verified for exact numerical parity between Python and JavaScript."

## Scene 5 — 1,000-MAU Cost & Margin Dashboard + Close (`2:20 – 2:45`, 25s)

- **Visual**: Return to **Section 4 (Embedded 1,000-MAU Cost & Margin Dashboard)** showing the comparison table (`$1.50/mo` static-cached classical ML vs `$100.88/mo` live multimodal LLM chain — `98.51%` savings) and the scaling table up to `50,000 MAU` (`$26.06/mo` vs `$4,308.75/mo`).
- **Voiceover**:
  > "Finally, our reproducible unit-economics model compares architectures at 1,000 monthly active users. Static-cached classical ML costs $1.50 per month versus over $100 for a live multimodal LLM chain—cutting infrastructure overhead by 98.5% while scaling safely to 50,000 users for just $26 a month. All code is MIT-licensed and documentation is CC BY 4.0. Thanks for watching."
