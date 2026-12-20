# Demo Video Script: PetFinder.my - AI Fur Good (Target Runtime: 2:45 / <= 3:00)

> **Provenance note**: the published demo video (https://youtu.be/JlrDgPLC3Mo) was recorded with the earlier
> no-photo prototype (`image_features_trained=false`), so its photo step shows heuristic-only meters. The live GitHub
> Pages demo now runs the promoted `v3_cover` real-photo-trained bundle (`image_features_trained=true`, `137.6 KB`, Kaggle GPU T4 x2 run): with
> Photo Count >= 1 an uploaded photo re-scores the listing; with Photo Count 0 the meters update but the estimate does not.

> **Format**: Clean 1080p screen recording + clear voiceover (no flashy transitions required; clarity and verifiable live inputs prioritized per rubric).
> **Pre-recording check**: Ensure `web/data/model_weights.json` is exported from real official Kaggle historical `train.csv` (so the fail-closed synthetic banner and `SYNTHETIC DEMO WEIGHTS` pill are cleared), and ensure zero personal notifications, secrets, or local home paths appear on screen.

---

## Scene 1 — Problem & Dual-Track Solution (`0:00 – 0:25`, 25s)

- **Visual**: Open live static web app (`web/index.html`) showing the header badges (`Static CDN + Edge Target: $1.50 / 1,000 MAU`, `Zero Server Inference Calls`, `Pure Digital Only`, `[SIMULATED PAYMENT HOOK -- Demo Mode]`).
- **Voiceover**:
  > "Hi, this is AI Fur Good—an ultra-low-cost shelter listing optimizer and pure-digital micro-sponsorship tool built for PetFinder.my. Slow-adopted pets drain shelter budgets, yet many suffer from fixable gaps like missing medical details, brief descriptions, or missing photos. Our prototype runs a trained classical ML model directly in the browser with zero server inference cost, targeting both the Main Track and the Budget Deployment Award."

## Scene 2 — Live Unseen-Input Scoring & Explainability (`0:25 – 1:10`, 45s)

- **Visual**:
  1. Click **Load Sparse High-Urgency Case** (senior dog, 0 photos, short ALL-CAPS description `URGENT FREE DOG`). Point to **High Urgency** badge, red feature-contribution bars (`has_no_photo`, `health_needs_care`, `desc_is_missing`), and the 4-item shelter checklist.
  2. Live edit the unseen input: change Photo Count from `0` to `4`, set Vaccinated/Dewormed/Sterilized to `Yes`, and type a clear 45-word bio with a care call to action. Watch the predicted urgency probability drop instantaneously (`<50 ms locally, $0.00 server cost`) and explanation bars flip green.
  3. Briefly select a local sample pet photo in the in-browser Canvas analyzer, noting transparently that when trained on tabular-only `train.csv` (`image_features_trained: false`), Canvas brightness/sharpness provides advisory checklist feedback only without distorting the ML logit.
- **Voiceover**:
  > "Here is a sparse listing with zero photos and a three-word bio. Client-side inference scores it as High Urgency in under a millisecond, highlighting which attributes drive risk and giving the shelter a concrete checklist. Now watch as we update photo count, confirm vaccinations, and add a clear bio: the urgency probability drops immediately with zero backend API calls. Our optional browser Canvas analyzer also checks local photo exposure and sharpness privately as an advisory checklist—never distorting the tabular-trained ML score."

## Scene 3 — Pure-Digital Micro-Sponsorship & Edge Anti-Abuse Rule Demo (`1:10 – 1:50`, 40s)

- **Visual**:
  1. Scroll to **Section 2 (Pure-Digital Care Micro-Sponsorship)**. Select `Vaccination & Deworming ($12)` and click **Simulate Digital Care Pledge**. Point out the `[SIMULATED PAYMENT HOOK]` badge, updated digital care progress bar, and transparent shelter allocation table (gateway fees charged on both donor and sponsor-match rails, zero physical merch or shipping).
  2. Move to **Section 3 (Anti-Abuse & Bot Protection Rule Demo)**. Click **Test Honeypot Bot**, **Test Duplicate Pledge**, **Test XSS Sanitization**, and **Test Burst Flood (5x)** in sequence, showing real-time `[BLOCKED]` and `[FLAGGED]` entries in the live audit log.
- **Voiceover**:
  > "For urgent pets, shelters publish pure-digital care milestones—such as vaccination or sterilization funds—with zero physical merchandise or shipping overhead. Every payment hook in this demo is clearly labeled as simulated, transparently charging gateway fees on both donor and sponsor-match rails. Next, we demonstrate our sliding-window anti-abuse rule set—honeypot detection, duplicate fingerprint blocking, HTML sanitization, and burst rate limiting. In production, this exact rule set runs at the edge via a free-tier edge worker and Turnstile per-IP control alongside payment webhooks."

## Scene 4 — Reproducible Kaggle Notebook & Dual CV Analysis (`1:50 – 2:20`, 30s)

- **Visual**: Switch to the public Kaggle Notebook (`petfinder_ai_fur_good_pipeline.ipynb`), scrolling through:
  - `AntiLeakageGuard` + BOM-safe `train.csv` schema discovery
  - Plain 5-fold Stratified CV AND `RescuerID`-Grouped Stratified K-Fold CV sensitivity table vs Majority Prior baseline
  - Honest subgroup error analysis (photo presence, description quality, age group, `AdoptionSpeed` buckets)
  - `137.6 KB` `model_weights.json` (under the `250 KB` edge budget) export to `/kaggle/working` and automated Python-vs-JS parity check across ASCII, Chinese, Malay, and emoji listings.
- **Voiceover**:
  > "Everything in the web app comes directly from our runnable public Kaggle Notebook on official historical PetFinder.my data—with zero live scraping of petfinder.my. We enforce strict anti-leakage guards, validate with both plain Stratified K-Fold and RescuerID-grouped Stratified K-Fold to prevent shelter-template leakage, report honest subgroup error rates, and verify exact Python-to-JavaScript numerical parity across English, Malay, Chinese, and emoji descriptions."

## Scene 5 — Like-for-Like 1,000-MAU Cost Dashboard + Close (`2:20 – 2:45`, 25s)

- **Visual**: Return to **Section 4 (Embedded 1,000-MAU Operating Cost & Margin Dashboard)** showing the 4-architecture table (Static-Cached Classical `$1.50/mo`, Serverless Classical `$12.19/mo`, Low-Cost LLM `$10.36/mo`, Premium LLM `$100.88/mo`), explicit Edge Guard + Webhook line, both Donor-Only (`94.10%`) and With-Match (`94.40%`) margins, and scaling up to `50,000 MAU` (`$40.00/mo` vs `$286.88/mo` Low-Cost LLM vs `$4,308.75/mo` Premium LLM).
- **Voiceover**:
  > "Finally, our like-for-like 1,000-MAU cost model budgets hosting, edge webhooks and anti-abuse, and inference across four architectures—including a low-cost LLM sensitivity tier. Static-cached classical ML costs $1.50 a month at 1,000 users—saving 85.5% over even a budget LLM API and 98.5% over a premium chain—while maintaining over 94% donor-only net margin and scaling to 50,000 users for just $40 a month. Code is MIT-licensed and documentation is CC BY 4.0. Thanks for watching."
