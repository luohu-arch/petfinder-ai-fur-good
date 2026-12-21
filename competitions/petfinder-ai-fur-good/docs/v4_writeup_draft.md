# PetFinder.my - AI Fur Good: v4 Writeup Draft (fail-closed template)

> **Status: DRAFT, not for submission yet.** Every metric that depends on the real-image
> Kaggle GPU T4 x2 run is written as `[PENDING_REAL_T4_RUN]`. Replace each one only with
> the value printed by `v4_candidate/v4_cv_report.md` from that run. If the promotion
> gate rejects the student, keep the "v3_cover stays deployed" wording and delete the
> student claims instead of softening them. Numbers that are already final (the
> deployed `v3_cover` bundle) are quoted from `docs/v3_cv_report.md`.

License: CC BY 4.0 (writeup), MIT (code).

## 1. The problem a shelter actually has

A Malaysian shelter volunteer posts a new dog at 11 pm with one dark phone photo and
four words of description. Listings like that wait longer. Our tool tells the volunteer,
before publishing, how likely the listing is to be slow to adopt (`AdoptionSpeed >= 3`)
and which concrete edits lower that risk: a better cover photo, care status filled in,
a fuller description in English, Malay or Chinese. It runs entirely in the browser, so
it costs the shelter nothing per listing and no photo ever leaves the phone.

## 2. What is deployed today (v3_cover, final numbers)

- Client-side ensemble: multilingual TF-IDF text logit + logistic + compact GBDT, inner-CV
  calibrated; 137,596-byte JSON bundle; Python vs JS parity `<= 1e-12`.
- Trained on the official historical data with cover-photo quality features from
  14,652 of 14,993 listings (Kaggle GPU T4 x2 run).
- 5-fold out-of-fold ROC-AUC: PlainCV 0.7080, RescuerID GroupCV 0.6895. GroupCV is the
  honest number: a rescuer never appears in both training and validation folds.

## 3. What v4 adds

### 3.1 int8 Micro-CNN student (experimental, gated)

A depthwise-separable CNN on the 64x64 cover photo (12,673 parameters, about 27 KB as
int8 JSON, about 1 ms per forward pass in plain JS) is distilled from a frozen
MobileNetV3-Small teacher inside each RescuerID training fold, and its logit becomes one
more feature for the unchanged v3 stack.

| Metric (RescuerID GroupCV, 5-fold OOF) | v3_cover, same folds | v4 + student |
|---|---|---|
| ROC-AUC | [PENDING_REAL_T4_RUN] | [PENDING_REAL_T4_RUN] |
| Macro-F1 | [PENDING_REAL_T4_RUN] | [PENDING_REAL_T4_RUN] |
| Brier | [PENDING_REAL_T4_RUN] | [PENDING_REAL_T4_RUN] |
| ECE | [PENDING_REAL_T4_RUN] | [PENDING_REAL_T4_RUN] |
| Listings with a decoded cover | [PENDING_REAL_T4_RUN] | [PENDING_REAL_T4_RUN] |
| Exported student bytes | n/a | [PENDING_REAL_T4_RUN] |
| Full bundle bytes | n/a | [PENDING_REAL_T4_RUN] |

Promotion is fail-closed. The student ships only if, on real Kaggle data with zero
shared rescuers, its GroupCV ROC-AUC is strictly above the deployed gate of 0.6895, it
beats the same-fold v3_cover on AUC without worse Brier or ECE (+0.002 tolerance), and
the bundle stays under 250 KB with export parity `<= 1e-6`.

Gate decision: [PENDING_REAL_T4_RUN] (`PROMOTE_V4` or `KEEP_V3_COVER`).

### 3.2 Shelter workflow features (shipped, no model change)

1. **Best Cover Picker**: drop 2-5 photos of the same pet; each is scored as the cover
   with the loaded model and the listing's fields, ranked by estimated risk.
2. **Batch Shelter CSV Triage**: score a whole CSV of listings in the tab, flag
   high-risk rows, download a checklist CSV with spreadsheet-formula injection guarded.
   Identifier columns such as RescuerID are ignored and never shown.
3. **English / Bahasa Melayu toggle** for every label, tip and photo warning.
4. **Shelter Cost-Sensitivity Calculator** (v4.1): 100 to 10,000 pets per month, edge
   inference vs an always-on server GPU vs a per-call cloud VLM, with the formula shown
   line by line (Section 5).
5. **Shelter Action Card (Save as PDF)** (v4.1): a one-page A4 digital staff checklist
   for the current pet (care steps, photo and description targets, top three model
   tips), saved as a PDF by the browser. Nothing is uploaded, and there is no print
   service, merchandise, warehousing or shipping.

## 4. Subgroup fairness and calibration

`python3 -m src.fairness_audit --csv data/raw/train.csv` audits out-of-fold predictions
per species, breed group, top breeds, age band, state and rescuer listing volume
(RescuerID values are bucketed and never printed). Each group gets ROC-AUC, Macro-F1,
Brier and 10-bin ECE; groups under 50 rows are suppressed, and ROC-AUC needs at least 5
rows per class. Groups whose AUC trails the overall by more than 0.05, or whose ECE
exceeds 0.10, are flagged. By default it audits a reproducible stdlib baseline (the v1
logistic model, RescuerID GroupCV OOF); `--oof-csv` audits the T4 run's own export,
`v4_candidate/oof_predictions.csv` (`PetID,y_true,y_prob` only, no RescuerID), which the
notebook writes whatever the gate decides.

| Audit on the T4 run's OOF predictions | Value |
|---|---|
| Overall GroupCV ROC-AUC / ECE | [PENDING_REAL_T4_RUN] |
| Largest AUC gap: species | [PENDING_REAL_T4_RUN] |
| Largest AUC gap: age band | [PENDING_REAL_T4_RUN] |
| Largest AUC gap: state | [PENDING_REAL_T4_RUN] |
| Largest AUC gap: rescuer volume | [PENDING_REAL_T4_RUN] |
| Flagged groups | [PENDING_REAL_T4_RUN] |

What we will say whatever the numbers are: small states and rare breeds have few
listings, so their estimates are less certain; the tool shows a probability and the
edits behind it, never a verdict on a pet; and shelters should not deprioritize any
animal because of a score.

## 5. Cost: why the browser wins the $5k low-cost prize

The calculator's assumptions are printed on the page and are illustrative, not quotes:
3 photos per pet scored twice; one always-on T4-class GPU at an assumed $0.35 per hour
(730 hours, $255.50 per month regardless of volume); a low-cost VLM at 1,800 input
tokens ($0.15 per 1M), 600 output tokens ($0.60 per 1M) and $0.0002 per image, about
$0.00083 per call, plus a $5 backend. Edge inference runs on the shelter's own device,
so it stays at $0.00 per month from 100 to 10,000 pets. At 10,000 pets per month the
same formula gives $255.50 for the GPU API and $54.80 for the VLM API. Replace the
assumed prices with a provider's current prices before quoting these.

The 1,000-MAU dashboard (Section 4 of the app, `src/cost_model.py`) keeps the full
like-for-like comparison including static hosting and the edge anti-abuse guard.

## 6. Honesty and limits

- The deployed model predicts a historical label from 2018-2019 PetFinder.my data. It
  is an estimate, not a guarantee, and it has never been tested on live listings.
- The student is experimental until the gate passes; the page says so in the Best Cover
  Picker status line and does not use it otherwise.
- Photo Count 0 listings ignore photo features, because no Photo Count 0 training
  listing had a photo.
- Donations and sponsor matches in the app are a labeled simulation.
- External assets: the official competition data and a frozen MobileNetV3-Small
  checkpoint attached as a Kaggle dataset; AI-assisted coding tools were used and are
  disclosed here.

## 7. Reproduce

1. `python3 -m unittest discover -s tests` (stdlib + Node; numpy tests skip without numpy).
2. `python3 scripts/build_v4_notebook.py --check`.
3. Kaggle: GPU T4 x2, Internet off, attach the competition data and the teacher
   checkpoint, Save & Run All on `notebooks/petfinder_v4_micro_cnn_student_t4.ipynb`.
   Run time: [PENDING_REAL_T4_RUN].
4. `python3 -m src.fairness_audit --csv data/raw/train.csv --oof-csv v4_candidate/oof_predictions.csv`.
5. Serve `web/` with `python3 -m http.server 8080` and open it.
