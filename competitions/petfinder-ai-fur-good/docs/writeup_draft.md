# PetFinder.my - AI Fur Good: Shelter Listing Optimizer & Pure-Digital Micro-Sponsorship

> **License**: Writeup & documentation under **CC BY 4.0**; source code under **MIT**.
> **Compliance**: Built exclusively on official historical Kaggle PetFinder.my datasets. Zero live scraping or automated requests to `petfinder.my`. Pure digital fundraising only (zero physical merchandise, printing, or shipping). All payment and sponsor-match hooks in the prototype are explicitly labeled `[SIMULATED PAYMENT HOOK -- Demo Mode]`.

---

## 1. Problem & Pure-Digital Product Thesis

Animal rescue shelters face a persistent, costly imbalance: while photogenic young pets are often adopted within days, older animals, pets needing minor medical care, and listings with sparse descriptions or missing photos frequently wait past 30 days (`AdoptionSpeed` 3 or 4 in historical PetFinder.my records). Every extra month in shelter care consumes food, boarding, and veterinary funds.

**AI Fur Good** pairs a lightweight, leak-guarded classical ML model with an ultra-low-cost static web application that solves both halves of the problem:

1. **Shelter Listing Optimizer**: Scores unseen pet listings entirely in the user's browser (`<50 KB` exported weights, `$0` server inference cost), explains which listing attributes drive slow-adoption urgency, and generates concrete copy and photo fixes.
2. **Pure-Digital Micro-Sponsorship**: Converts high-urgency listings into shareable digital care milestones (vaccination micro-grants, sterilization vouchers, 30-day senior care pools) with transparent cost-to-shelter allocation—zero physical goods or logistics overhead.

---

## 2. Data Science & Modeling (30%)

### Problem Framing & Anti-Leakage Controls
- **Target**: Binary `high_urgency = 1` when historical `AdoptionSpeed >= 3` (adopted after 31–90 days or unadopted at 100 days), `0` for `AdoptionSpeed <= 2`.
- **Leakage Guard (`AntiLeakageGuard`)**: Automatically validates the historical schema and blocks identifier/target/post-outcome columns (`PetID`, `Name`, `RescuerID`, `AdoptionSpeed`, and `post_*`/`target_*`/`outcome_*` patterns) before feature extraction.
- **Validation Protocol**: Deterministic 5-fold Stratified Cross-Validation (`seed=42`). All feature means and standard deviations (`FeaturePreprocessor`) are fit strictly inside each training fold to prevent fold leakage. *(Week-2 Notebook also checks `RescuerID` group sensitivity on real historical data.)*

### Interpretable Feature Families (29 Features)
1. **Tabular Pet Attributes (15)**: species, log age, puppy/kitten and senior flags, mixed-breed indicator, gender, size, medical readiness composite (vaccinated + dewormed + sterilized), health-care flag, log adoption fee, free flag, group size, video flag, log photo count, zero-photo flag.
2. **Text Readability & Listing Quality (10)**: log character/word counts, sentence count, average word/sentence length, bounded readability score, call-to-action cue, medical-detail cue, ALL-CAPS ratio, missing-description flag.
3. **Cheap Image-Quality Signals (4)**: exposure brightness deviation, sharpness score, aspect-ratio distortion, plus an explicit availability indicator so tabular-only listings degrade gracefully.

### Out-of-Fold Validation vs Baseline (Real Historical Dataset)
*(Metrics below are reserved for official Kaggle historical `train.csv` after manual download; synthetic verification runs are never reported here.)*

| Metric (5-Fold OOF) | Majority Prior Baseline | L2 Classical Logistic | Delta |
|---|---:|---:|---:|
| Accuracy | `[FILL_AFTER_REAL_CV]` | `[FILL_AFTER_REAL_CV]` | `[FILL_AFTER_REAL_CV]` |
| Macro-F1 | `[FILL_AFTER_REAL_CV]` | `[FILL_AFTER_REAL_CV]` | `[FILL_AFTER_REAL_CV]` |
| ROC-AUC | `[FILL_AFTER_REAL_CV]` | `[FILL_AFTER_REAL_CV]` | `[FILL_AFTER_REAL_CV]` |
| Brier Score (lower is better) | `[FILL_AFTER_REAL_CV]` | `[FILL_AFTER_REAL_CV]` | `[FILL_AFTER_REAL_CV]` |
| Calibration ECE (lower is better) | `[FILL_AFTER_REAL_CV]` | `[FILL_AFTER_REAL_CV]` | `[FILL_AFTER_REAL_CV]` |

### Honest Error Analysis & Limitations
- **Subgroup Diagnostics**: The public Notebook reports OOF error rates across five operational slices (`photo_presence`, `description_quality`, `age_group`, `species`, and original `AdoptionSpeed` 0–4) plus the top confident false positives and false negatives (`[FILL_AFTER_REAL_CV: summarize highest-error subgroup and residual drivers]`).
- **Known Limitations**: Tabular and lightweight visual/text heuristics cannot observe shelter foot traffic, local breed trends, or offline foster networks. Predictions are therefore framed as **listing-improvement and triage guidance**, never as automated euthanasia or intake rejections.

---

## 3. Impact, Viability & Anti-Abuse (30%)

- **Money Flow to Shelters**: Supporters fund concrete, purely digital shelter care goals (e.g., `$12` vaccination micro-grant, `$25` sterilization voucher, `$40` senior care pool). In production, funds route via verified local payment gateways directly to registered shelter accounts, minus gateway fees and negligible static hosting costs. In this hackathon demo, all payment actions and `+15%` sponsor-match multipliers are clearly badged `[SIMULATED PAYMENT HOOK -- Demo Mode]`.
- **Donor & Sponsor Motivation**: Donors receive an instant, transparent allocation ledger showing the exact share reaching shelter care (`~94.9%` net margin under baseline assumptions) and a shareable digital care card; community/brand sponsors gain verifiable matching visibility on high-urgency pets.
- **Bot & Abuse Prevention**:
  1. *Zero Unbounded Compute*: Client-side inference eliminates token-exhaustion attacks.
  2. *Built-In `AntiAbuseGuard`*: Enforces a sliding-window rate limiter (4 pledges / 30s), hidden honeypot form trap, duplicate pledge fingerprint cooldown, high-amount anomaly flagging (`>=$250`), and HTML/script sanitization. Judges can trigger all four abuse tests directly from the demo UI.

---

## 4. Functionality & User Experience (20%)

- **Instant Client-Side Scoring**: `web/app.js` loads `web/data/model_weights.json` (`<50 KB`) and computes exact feature standardization, logit contributions, urgency tier, and actionable shelter tips in `<50 ms` locally. Automated Python-vs-Node parity tests confirm `max_abs_diff <= 1e-6` across unseen listings, including missing descriptions and missing image metrics.
- **In-Browser Canvas Photo Check**: Shelters can optionally select a local pet photo to estimate brightness, sharpness, and aspect ratio on an HTML5 `<canvas>` without uploading files to any server.
- **Edge-Case Handling**: Gracefully handles empty descriptions, zero photos, extreme numeric inputs, and offline `file://` viewing via an auto-generated local fallback bundle.

---

## 5. Operating Cost & Margin (10% — Budget Deployment Award Target)

Every figure below is reproducibly generated by `src/cost_model.py` (`web/data/cost_summary.json`) assuming **1,000 MAU**, 2.5 sessions/MAU, 3.0 inferences/session (7,500 monthly inferences), simulated 2.5% donor conversion at `$12` average digital pledge, 15% optional sponsor match, and simulated `2.9% + $0.30` gateway fees:

| Architecture | Hosting / mo | Inference / mo | Total Infra / mo | Cost / 1k MAU | Gross Raised (Sim) | Net to Shelters | Net Margin | Break-Even Donors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Static-Cached Classical ML (Target)** | **$1.50** | **$0.00** | **$1.50** | **$1.50** | $345.00 | **$327.30** | **94.87%** | **1** |
| Serverless Classical API (Mid-Tier) | $12.00 | $0.19 | $12.19 | $12.19 | $345.00 | $316.61 | 91.77% | 1 |
| Live Multimodal LLM API Chain | $18.00 | $82.88 | $100.88 | $100.88 | $345.00 | $227.93 | 66.07% | 8 |

- **Budget Advantage**: Static-cached classical ML saves **$99.37/month (98.51% infrastructure reduction)** at 1,000 MAU compared to a live multimodal LLM chain.
- **Scale Resilience**: At 50,000 MAU, static-cached infrastructure rises gently to **$26.06/month**, whereas a live LLM chain reaches **$4,308.75/month**—protecting shelter margins even during viral adoption campaigns.

---

## 6. Reproducibility, Tools & Licensing (10%)

- **Deliverables**: Public end-to-end Kaggle Notebook (`notebooks/petfinder_ai_fur_good_pipeline.ipynb`), static web demo (`web/`), public GitHub repository, automated 25+ test suite, and `<=3`-minute walkthrough video.
- **Disclosure (Reasonableness Standard)**: Standard AI coding assistants were used for scaffolding, test generation, and documentation review; all model training and evaluation run reproducibly on free Kaggle CPU resources using open-source Python.
- **Licenses**: Code released under **MIT**; Writeup and documentation under **CC BY 4.0**.
