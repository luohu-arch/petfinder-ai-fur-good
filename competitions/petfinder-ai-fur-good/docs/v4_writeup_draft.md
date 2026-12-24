# PetFinder.my - AI Fur Good: a Free In-Browser Listing Coach and Digital Care Fund for Shelters

License: CC BY 4.0 (writeup), MIT (code).
Live demo: https://luohu-arch.github.io/petfinder-ai-fur-good/ |
Code: https://github.com/luohu-arch/petfinder-ai-fur-good

> Every model metric is copied from the real-image Kaggle GPU T4 x2 run (`docs/v4_cv_report.md`, `docs/v4_promotion_gate.json`, `docs/fairness_audit_v4.json`); costs come from src/cost_model.py (`web/data/cost_summary.json`). `scripts/verify_v41_release.py` re-checks every model and fairness number. Donations and sponsor matches are a labeled simulation.

## Executive summary

- **Who it helps:** shelter volunteers publishing PetFinder.my listings on a phone.
- **What changes:** before publishing, the page estimates slow-adoption risk and ranks concrete edits. On the default sparse listing the live estimate falls from 85.1% to 63.4% after care fields, a fuller description and photos.
- **Money:** a pure-digital care fund turns attention into shelter income; at 1,000 monthly active users (MAU) infrastructure costs $1.50 per month, 0.5% of simulated donations.
- **Honest model:** RescuerID GroupCV ROC-AUC 0.6907 (a tie with v3_cover), 10-bin ECE 0.0146, all in a 157,912-byte browser bundle.

## 1. The problem a shelter actually has (Impact)

A Malaysian volunteer posts a new dog at 11 pm with one dark phone photo and the line "URGENT FREE DOG". Listings like that wait longer. Our page estimates how likely the listing is to be slow to adopt (`AdoptionSpeed >= 3`) and which edits lower that risk: a better cover, care status filled in, a fuller description in English, Malay or Chinese. It runs in the browser: nothing per listing, and no photo leaves the phone.

What a volunteer sees on the live page (model estimates, not adoption guarantees):

| Step on the default listing | Estimated slow-adoption risk |
|---|---|
| One line, no photo | 85.1% |
| Care fields set to Yes, fuller description | 81.8% |
| Photo Count 0 to 1 | 64.9% |
| Three local photos added | 64.4% |
| "Make cover" on the recommended photo | 63.4% |

Features: **live photo upload** (the cover's Micro-CNN logit feeds the model), **Best Cover Picker** (2-5 photos ranked as cover), **Batch Shelter CSV Triage** (flags high-risk rows; RescuerID ignored; formula-guarded download), an **English / Bahasa Melayu toggle**, and a one-page A4 **Shelter Action Card** saved as PDF with nothing uploaded.

## 2. Money flow to shelters and anti-abuse (Impact & Viability)

**Money flow.** A high-risk listing can become a shareable digital care goal. Supporters fund milestones: $12 vaccination and deworming (goal $60), $25 spay/neuter voucher (goal $100) or $40 30-day senior care pool (goal $160). A community sponsor adds a +15% match. The page shows where each dollar goes (pledge, match, gateway fees, infrastructure, net to the care fund) and a copyable care card. Everything is digital: no merchandise, printing, warehousing or shipping. Payment hooks are badged `[SIMULATED PAYMENT HOOK -- Demo Mode]`; real funds would reach the shelter through a verified local payment rail.

**Bot, abuse and fraud defenses.**

1. *No inference bill to abuse:* scoring runs on the visitor's device.
2. *Pledge rule set, demonstrated live:* a hidden honeypot field blocks form bots; a sliding window allows 4 pledges per 30 s; a duplicate-pledge fingerprint blocks repeats within 60 s; amounts outside $1-$500 are rejected; pledges of $250 or more are flagged for shelter review; donor notes are stripped of HTML and capped at 120 characters. A live log shows blocked and flagged counts.
3. *Production design:* the same rules run on a free-tier edge worker with Turnstile and per-IP limits before the payment webhook. Client state alone is not server enforcement, and the page says so.

## 3. Operating cost at 1,000 MAU (Cost & Margin)

Simulated unit economics from src/cost_model.py: 1,000 MAU, 2.5 sessions and 3 inferences per session (7,500 inferences), 2.5% donor conversion, $12 average pledge ($300 gross, 25 donors), +15% sponsor match ($45), gateway fees of 2.9% + $0.30 on both rails ($17.81). Edge guard and webhook: $0 on a free tier, paid above 5,000 MAU.

| Architecture | Infra per month | Net to shelters, donors only | Net with +15% match | Break-even donors (no match / match) |
|---|---:|---:|---:|---:|
| **Static CDN + browser classical ML (ours)** | **$1.50** | **$282.30 (94.1%)** | **$325.69 (94.4%)** | **1 / 1** |
| Serverless classical API | $12.19 | $271.61 (90.54%) | $315.01 (91.31%) | 2 / 1 |
| Low-cost multimodal LLM API | $10.36 | $273.44 (91.15%) | $316.84 (91.84%) | 1 / 1 |
| Premium multimodal LLM chain | $100.88 | $182.93 (60.98%) | $226.32 (65.60%) | 9 / 8 |

Ours is 85.52% cheaper than the low-cost LLM and 98.51% cheaper than the premium chain; at 50,000 MAU it is $40.00 per month against $286.88 and $4,308.75. The per-pet calculator agrees: at 10,000 pets per month, edge inference is $0.00 versus $255.50 for an always-on T4-class GPU and $54.80 for a low-cost VLM API (illustrative prices). Conversion, match and fee rates are assumptions.

## 4. The model (Data Science)

The deployed `v4_student` bundle is the v3_cover client-side ensemble (multilingual TF-IDF text logit + logistic + compact GBDT) plus one feature: the logit of an int8 Micro-CNN (12,673 parameters) on the 64x64 cover photo, distilled from a frozen MobileNetV3-Small teacher inside each RescuerID training fold. Official data only: 46,503 photos decoded, covers for 14,652 of 14,993 listings (341 listings skipped at Photo Count 0), 0 RescuerIDs shared across folds.

| RescuerID GroupCV, 5-fold OOF | v3_cover, same folds | v4_student |
|---|---|---|
| ROC-AUC | 0.6895 | 0.6907 |
| Macro-F1 | 0.6398 | 0.6449 |
| Brier | 0.2230 | 0.2227 |
| ECE (5 bins, report) | 0.0089 | 0.0063 |
| Listings with a decoded cover | 14,652 | 14,652 |
| Exported student bytes | n/a | 27,072 |
| Full bundle bytes | n/a | 157,912 |

**Dual CV, read honestly.** v3_cover scores PlainCV 0.7080 but GroupCV 0.6895: random folds leak rescuer style, so we quote GroupCV. The student's gain (+0.0012 ROC-AUC) is a tie within fold noise (it leads on 3 of 5 folds); we keep it for live cover scoring at zero regression. The server-only teacher reference is 0.7001 but exceeds the 250 KB budget.

**PROMOTE_V4_STUDENT**: 10 of 10 checks passed, including GroupCV AUC strictly above the deployed gate of 0.6895 on real data, no worse Brier or ECE than same-fold v3_cover (+0.002 tolerance), bundle (157,912 bytes) under 250 KB, and export parity `|dp|` 7.201e-09.

**Two ECE numbers.** The report uses 5 equal-width bins (0.0063); the audit uses 10 (0.0146, the one we quote). Same predictions; finer bins expose more miscalibration.

**Edge realism.** One student forward pass takes about 0.9 ms in a desktop Node benchmark; low-end phones are unmeasured.

## 5. Fairness and limits (Ethics)

We audited the T4 run's own 14,993 out-of-fold predictions: ROC-AUC, Macro-F1, Brier and 10-bin ECE per group; groups under 50 rows are suppressed; groups trailing overall AUC by more than 0.05, or with ECE above 0.10, are flagged.

| Metric | Value |
|---|---|
| Overall GroupCV ROC-AUC / ECE (10 bins) | 0.6907 / 0.0146 |
| AUC gap: species | 0.0177 (Dog 0.6936, Cat 0.6759), 0 flagged |
| AUC gap: breed group | 0.0281, 0 flagged |
| AUC gap: age band | 0.0498, 0 flagged |
| AUC gap: rescuer volume | 0.0713, 0 flagged |
| AUC gap: state | 0.1265, 5 of 9 reported flagged |
| AUC gap: top breed | 0.1086, 3 of 9 flagged |

Three cat breeds rank worse: Domestic Long Hair (n 296, AUC 0.6127), Siamese (n 264, ECE 0.1464) and Persian (n 221, ECE 0.1307); for Siamese and Persian the model over-predicts slow adoption (mean 0.4821 and 0.4358 against observed 0.3447 and 0.3258). Perak ranks worse (AUC 0.6355); Negeri Sembilan, Melaka, Kedah and Pahang are miscalibrated (ECE 0.1046 to 0.1462). Terengganu, Sabah, Kelantan, Sarawak and Labuan have under 50 listings, so we cannot vouch for East Malaysia or the smaller states.

**Use policy: a score guides listing edits and fundraising, never intake, treatment or euthanasia decisions; shelters should not deprioritize any animal because of a score.**

Other limits: labels are historical (2018-2019), untested on live listings; Photo Count 0 listings ignore photo features; donations are simulated; external assets are the competition data and a frozen MobileNetV3-Small checkpoint; AI-assisted coding tools were used.

## 6. Reproduce (Demo & Reproducibility)

From `competitions/petfinder-ai-fur-good/`:

1. `python3 -m unittest discover -s tests`.
2. Kaggle: GPU T4 x2, Internet off, attach the competition data and teacher checkpoint, Save & Run All on `notebooks/petfinder_v4_micro_cnn_student_t4.ipynb`.
3. Serve `web/` with `python3 -m http.server 8080`; `python3 scripts/verify_v41_release.py` gates the model, fairness and release checks.

**Rubric map:** Data Science 30% (Section 4); Impact & Viability 30% (Sections 1-2); Functionality & UX 20% (Section 1, live demo); Cost & Margin 10% (Section 3); Writeup & Video 10% (video, Section 6).
