# v2 Cross-Validation Report (auto-generated from the v2 training run)

Official historical Kaggle `train.csv` (14,993 listings, 5,595 rescuers). Target: `AdoptionSpeed >= 3`. 5-fold OOF, seed 42; identical outer folds for every row. GroupCV: zero shared `RescuerID` between train and validation (asserted for outer and inner folds).

- `local_train_images_present: false` / `image_features_trained: false`
- Exported `web/data/model_weights.json`: 118,983 bytes; GBDT trees: 141 (median of the GroupCV inner-CV choices), depth 3; scikit-learn 1.6.1, numpy 2.0.2
- Selection (per outer fold and for the final model): `n_trees` = argmin of the MEAN inner-CV staged log-loss curve; blend weight on the logistic model chosen from [0.25, 0.5, 0.75, 1.0] (floor 0.25) on pooled cross-fitted inner OOF logits; Platt fit on the same pooled OOF logits and kept only if its cross-fitted inner log-loss beats the uncalibrated blend, otherwise identity (a=0, b=1).
- Final model: w_linear=0.25, Platt a=0.0, b=1.0 (platt_used=false; inner log-loss raw 0.639841 vs Platt 0.640218)
- Text vocabulary: top 2500 terms; a term is eligible only if listings from >= 25 distinct rescuers inside the training fold use it (hard floor on real data; drops personal sign-offs, names and contact fragments). Set for privacy, not tuned on CV.
- Native sklearn vs exported-JSON max |dp| (500 rows): 5.568e-09
- CV tree counts: plain [321, 321, 325, 254, 320], group [173, 133, 141, 226, 127]; blend weights: plain [0.25, 0.25, 0.25, 0.25, 0.25], group [0.25, 0.25, 0.25, 0.25, 0.25]

## Ablation

| Stage | PlainCV ROC-AUC | PlainCV Macro-F1 | PlainCV Acc | PlainCV Brier | PlainCV ECE | GroupCV ROC-AUC | GroupCV Macro-F1 | GroupCV Acc | GroupCV Brier | GroupCV ECE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1 baseline (25-feature tabular+readability logistic) | 0.6465 | 0.6077 | 0.6084 | 0.2341 | 0.0085 | 0.6439 | 0.6051 | 0.6058 | 0.2348 | 0.0089 |
| + tabular domain interactions (logistic) | 0.6670 | 0.6215 | 0.6216 | 0.2290 | 0.0036 | 0.6639 | 0.6202 | 0.6204 | 0.2300 | 0.0054 |
| + description NLP (word/char TF-IDF logit + EN/MS/ZH care cues) | 0.6849 | 0.6362 | 0.6362 | 0.2241 | 0.0067 | 0.6698 | 0.6226 | 0.6227 | 0.2285 | 0.0072 |
| + compact GBDT + calibrated blend (v2 export) | 0.7048 | 0.6454 | 0.6454 | 0.2182 | 0.0039 | 0.6849 | 0.6350 | 0.6352 | 0.2243 | 0.0090 |
| + real historical image-quality features | n/a (no local `train_images/`) | -- | -- | -- | -- | -- | -- | -- | -- | -- |

## Per-fold calibration of the v2 export stage (outer validation folds)

Calibration slope = logistic-regression slope of the outcome on logit(p); 1 is ideal, > 1 means the predictions are under-confident (too close to 0.5).

| CV | Fold | n_trees | w_linear | Platt used | Platt a | Platt b | ECE | Calibration slope | Mean pred | Observed rate |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|
| plain | 1 | 321 | 0.25 | false | 0.0 | 1.0 | 0.0143 | 1.0867 | 0.4988 | 0.4973 |
| plain | 2 | 321 | 0.25 | false | 0.0 | 1.0 | 0.0182 | 1.0426 | 0.4978 | 0.4972 |
| plain | 3 | 325 | 0.25 | false | 0.0 | 1.0 | 0.0132 | 1.0100 | 0.4943 | 0.4973 |
| plain | 4 | 254 | 0.25 | false | 0.0 | 1.0 | 0.0048 | 1.0489 | 0.4942 | 0.4973 |
| plain | 5 | 320 | 0.25 | false | 0.0 | 1.0 | 0.0273 | 1.0593 | 0.5043 | 0.4973 |
| group | 1 | 173 | 0.25 | true | 0.0039 | 1.0729 | 0.0239 | 0.8361 | 0.4928 | 0.4973 |
| group | 2 | 133 | 0.25 | false | 0.0 | 1.0 | 0.0071 | 1.0410 | 0.4969 | 0.4972 |
| group | 3 | 141 | 0.25 | false | 0.0 | 1.0 | 0.0224 | 0.8988 | 0.5044 | 0.4973 |
| group | 4 | 226 | 0.25 | false | 0.0 | 1.0 | 0.0180 | 1.0742 | 0.4820 | 0.4973 |
| group | 5 | 127 | 0.25 | false | 0.0 | 1.0 | 0.0546 | 1.5826 | 0.5020 | 0.4973 |

Pooled OOF calibration slope: v1 plain 0.972, group 0.9488; v2 plain 1.0493, group 1.0514.

## Subgroup error analysis (threshold 0.5)

| CV | Subgroup | Count | Observed slow rate | v1 error | v2 error | v1 mean pred | v2 mean pred | v1 AUC | v2 AUC |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| plain | `speed_3` | 3259 | 1.0000 | 0.5361 | 0.5066 | 0.4966 | 0.5052 | -- | -- |
| plain | `speed_4` | 4197 | 1.0000 | 0.3488 | 0.2514 | 0.5558 | 0.6018 | -- | -- |
| plain | `no_photo` | 341 | 0.7243 | 0.2698 | 0.2727 | 0.7243 | 0.7120 | -- | -- |
| plain | `dog` | 8132 | 0.5365 | 0.3887 | 0.3473 | 0.5368 | 0.5375 | 0.6483 | 0.7128 |
| plain | `cat` | 6861 | 0.4508 | 0.3950 | 0.3632 | 0.4509 | 0.4509 | 0.6308 | 0.6841 |
| group | `speed_3` | 3259 | 1.0000 | 0.5357 | 0.5207 | 0.4968 | 0.4978 | -- | -- |
| group | `speed_4` | 4197 | 1.0000 | 0.3531 | 0.2797 | 0.5539 | 0.5818 | -- | -- |
| group | `no_photo` | 341 | 0.7243 | 0.2669 | 0.2845 | 0.7251 | 0.6982 | -- | -- |
| group | `dog` | 8132 | 0.5365 | 0.3917 | 0.3620 | 0.5364 | 0.5320 | 0.6454 | 0.6879 |
| group | `cat` | 6861 | 0.4508 | 0.3972 | 0.3682 | 0.4508 | 0.4525 | 0.6276 | 0.6692 |

## Reproduce

```sh
uv venv .venv && uv pip install --python .venv/bin/python numpy scipy scikit-learn pillow
.venv/bin/python competitions/petfinder-ai-fur-good/src/v2_train.py --export-web-bundle \
  --report-md competitions/petfinder-ai-fur-good/docs/v2_cv_report.md
```

The shipped trees come from scikit-learn `GradientBoostingClassifier`, so local and Kaggle runs share one backend.
