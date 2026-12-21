# PetFinder.my - AI Fur Good: v4.1 Writeup

> Every v4 metric below is copied verbatim from the real-image Kaggle GPU T4 x2 run
> (`docs/v4_cv_report.md`, `docs/v4_promotion_gate.json`, `docs/fairness_audit_v4.json`),
> whose `src/` files are byte-identical to this repo's. `v3_cover` numbers come from
> `docs/v3_cv_report.md`. `scripts/verify_v41_release.py` re-checks every number.

License: CC BY 4.0 (writeup), MIT (code).
Live demo: https://luohu-arch.github.io/petfinder-ai-fur-good/ |
Code: https://github.com/luohu-arch/petfinder-ai-fur-good

## 1. The problem a shelter actually has

A Malaysian shelter volunteer posts a new dog at 11 pm with one dark phone photo and
four words of description. Listings like that wait longer. Our tool tells the volunteer,
before publishing, how likely the listing is to be slow to adopt (`AdoptionSpeed >= 3`)
and which concrete edits lower that risk: a better cover photo, care status filled in,
a fuller description in English, Malay or Chinese. It runs entirely in the browser, so
it costs the shelter nothing per listing and no photo ever leaves the phone.

## 2. What is deployed today (v4_student)

- The browser bundle `web/data/model_weights.json` is now the promoted `v4_student`
  (157,912 bytes): the v3_cover client-side ensemble (multilingual TF-IDF text logit +
  logistic + compact GBDT) plus one extra feature, the logit of an int8 Micro-CNN run
  on the 64x64 cover photo. Native vs exported max `|dp|` 7.201e-09.
- Trained on the official historical data: 46,503 photos decoded, 14,652 of 14,993
  listings with a decoded cover, 0 failed decodes, 341 listings skipped because their
  Photo Count is 0, and 0 shared RescuerIDs between any training and validation fold.
- The previous bundle, `v3_cover` (137,596 bytes, PlainCV 0.7080 / GroupCV 0.6895),
  stays in git history and is the paired baseline below.

## 3. What v4 adds

### 3.1 int8 Micro-CNN student (promoted by the gate)

A depthwise-separable CNN on the 64x64 cover photo (12,673 parameters, 27,072 bytes as
int8 JSON, about 1 ms per forward pass in plain JS) is distilled from a frozen
MobileNetV3-Small teacher inside each RescuerID training fold, and its logit becomes one
more feature for the unchanged v3 stack.

| Metric (RescuerID GroupCV, 5-fold OOF) | v3_cover, same folds | v4 + student |
|---|---|---|
| ROC-AUC | 0.6895 | 0.6907 |
| Macro-F1 | 0.6398 | 0.6449 |
| Brier | 0.2230 | 0.2227 |
| ECE (5 bins, report) | 0.0089 | 0.0063 |
| Listings with a decoded cover | 14,652 | 14,652 |
| Exported student bytes | n/a | 27,072 |
| Full bundle bytes | n/a | 157,912 |

Same run, same folds, same text logits: the only difference is the student feature. The
server-only teacher reference is 0.7001; the 27 KB student recovers a small part of that gap. The gain is real but small
(+0.0012 ROC-AUC); the student leads on 3 of 5 folds and trails slightly on 2
(bundle metadata `fold_auc`).

Promotion is fail-closed. The student ships only if, on real Kaggle data with zero
shared rescuers, its GroupCV ROC-AUC is strictly above the deployed gate of 0.6895, it
beats the same-fold v3_cover on AUC without worse Brier or ECE (+0.002 tolerance), and
the bundle stays under 250 KB with export parity `<= 1e-6`.

Gate decision: **PROMOTE_V4_STUDENT**, 10 of 10 checks passed (the rules above plus
at least 10,000 real covers, teacher embeddings present and the trainer finished). The
report counts 30 torch trainer runs, 0 numpy runs and 0 torch fallbacks; the bundle's metadata snapshot, taken
after the final fit, counts 36 torch runs.

### 3.2 Shelter workflow features

1. **Live photo upload** (Section 1): the cover photo's student logit now feeds the
   deployed model directly, next to its photo-quality features.
2. **Best Cover Picker**: 2-5 photos of one pet, each scored as the cover (student
   logit included) and ranked by estimated risk.
3. **Batch Shelter CSV Triage**: score a CSV in the tab, flag high-risk rows, download a
   formula-guarded checklist CSV. Identifier columns such as RescuerID are ignored.
4. **English / Bahasa Melayu toggle** for every label, tip and photo warning.
5. **Shelter Cost-Sensitivity Calculator** (v4.1): 100 to 10,000 pets per month, edge
   vs server GPU vs cloud VLM, formula shown line by line (Section 5).
6. **Shelter Action Card (Save as PDF)** (v4.1): a one-page A4 digital staff checklist
   for the current pet. Nothing is uploaded; no print service, merchandise,
   warehousing or shipping.

## 4. Subgroup fairness and calibration

`python3 -m src.fairness_audit --csv data/raw/train.csv --oof-csv oof_predictions.csv`
audited the T4 run's own 14,993 out-of-fold v4_student predictions per species, breed
group, top breeds, age band, state and rescuer listing volume (RescuerID values are
bucketed and never printed). Each group gets ROC-AUC, Macro-F1, Brier and 10-bin ECE;
groups under 50 rows are suppressed, and ROC-AUC needs at least 5 rows per class.
Groups whose AUC trails the overall by more than 0.05, or whose ECE exceeds 0.10, are
flagged. The OOF file and the training CSV stay private and are not in this repo.

| Audit on the T4 run's OOF predictions | Value |
|---|---|
| Overall GroupCV ROC-AUC / ECE (10 bins) | 0.6907 / 0.0146 |
| AUC gap: species | 0.0177 (Dog 0.6936 vs Cat 0.6759), 0 flagged |
| AUC gap: breed group | 0.0281 (mixed 0.6968 vs single 0.6687), 0 flagged |
| AUC gap: age band | 0.0498, 0 flagged |
| AUC gap: state | 0.1265; 5 of 9 reported states flagged, 5 of 14 suppressed |
| AUC gap: rescuer volume | 0.0713, 0 flagged |
| Flagged groups | breed1: Domestic Long Hair, Siamese, Persian; state: Perak, Negeri Sembilan, Melaka, Kedah, Pahang |

**Why two ECE numbers.** The report's 0.0063 and the audit's 0.0146 describe the same
predictions (overall ROC-AUC 0.6907, Macro-F1 0.6449 and Brier 0.2227 agree exactly).
The training report bins probabilities into 5 equal-width bins; the audit uses 10.
Finer bins expose more miscalibration, so 0.0146 is the stricter number and the one we
quote for calibration.

**The flagged cohorts, honestly.** The big groups are close: species, breed group, age
band and rescuer volume have no flagged group. The flags sit in smaller cohorts. Three
cat breeds rank worse than average: Domestic Long Hair (n 296, AUC 0.6127), Siamese
(n 264, AUC 0.6320, ECE 0.1464) and Persian (n 221, AUC 0.6062, ECE 0.1307). For
Siamese and Persian the model over-predicts slow adoption (mean prediction 0.4821 and
0.4358 against observed slow rates of 0.3447 and 0.3258). In the states, Perak ranks
worse (AUC 0.6355), and Negeri Sembilan, Melaka, Kedah and Pahang are miscalibrated
(ECE 0.1046 to 0.1462) though their AUC stays within 0.05 of overall. Terengganu, Sabah,
Kelantan, Sarawak and Labuan have fewer than 50 listings each, so they are not scored,
and we cannot vouch for the model in East Malaysia or the smaller states.

What we say: estimates for small states and rare breeds are less certain; the tool
shows a probability and the edits behind it, never a verdict on a pet; and shelters
should not deprioritize any animal because of a score.

## 5. Cost: why the browser wins the $5k low-cost prize

Assumptions are printed on the page and are illustrative, not quotes: 3 photos per pet
scored twice; one always-on T4-class GPU at an assumed $0.35 per hour
(730 hours, $255.50 per month regardless of volume); a low-cost VLM at 1,800 input
tokens ($0.15 per 1M), 600 output tokens ($0.60 per 1M) and $0.0002 per image, about
$0.00083 per call, plus a $5 backend. Edge inference, Micro-CNN included, runs on the
shelter's own device, so it stays at $0.00 per month from 100 to 10,000 pets. At 10,000
pets per month the same formula gives $255.50 for the GPU API and $54.80 for the VLM
API.

## 6. Honesty and limits

- The deployed model predicts a historical label from 2018-2019 PetFinder.my data. It
  is an estimate, not a guarantee, and it has never been tested on live listings.
- The student adds +0.0012 GroupCV ROC-AUC. It is a small, gated improvement, not a
  breakthrough; the server-only teacher (0.7001) remains out of reach in 250 KB.
- Calibration is weaker for the flagged breeds and states in Section 4.
- Photo Count 0 listings ignore photo features and the student, because no Photo Count
  0 training listing had a photo.
- Donations and sponsor matches are a labeled simulation.
- External assets: the official competition data and a frozen MobileNetV3-Small
  checkpoint (Kaggle dataset); AI-assisted coding tools were used.

## 7. Reproduce

1. `python3 -m unittest discover -s tests` (stdlib + Node; numpy tests skip without numpy).
2. `python3 scripts/build_v4_notebook.py --check`.
3. Kaggle: GPU T4 x2, Internet off, attach the competition data and the teacher
   checkpoint, Save & Run All on `notebooks/petfinder_v4_micro_cnn_student_t4.ipynb`.
   The exported artifacts do not record the wall-clock run time.
4. `python3 -m src.fairness_audit --csv data/raw/train.csv --oof-csv v4_candidate/oof_predictions.csv`.
5. Serve `web/` with `python3 -m http.server 8080` and open it.
6. `python3 scripts/build_v41_demo_video.py --out-dir DIR` records the demo video from the
   live page in headless Chrome; `python3 scripts/verify_v41_release.py --video FILE` gates it.
