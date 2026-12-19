# v2 Cross-Validation Report (auto-generated from the v2 training run)

Official historical Kaggle `train.csv` (14,993 listings, 5,595 rescuers). Target: `AdoptionSpeed >= 3`. 5-fold OOF, seed 42; identical outer folds for every row. GroupCV: zero shared `RescuerID` between train and validation (asserted for outer and inner folds).

- Produced by the public Kaggle Notebook Version 2 (https://www.kaggle.com/code/kaee0088/petfinder-my-ai-fur-good-classical-ml-dual-cv): one `Save & Run All` CPU session, ~64 min (Kaggle banner "1 hour and 4 minutes"; final log timestamp 3,845.8 s), with the official `train_images/` attached; image-quality features loaded for 14,652 of 14,993 listings (the other 341 have no photo). The exported files were downloaded unchanged into `web/data/`.
- `local_train_images_present: true` / `image_features_trained: true`
- Exported `web/data/model_weights.json`: 133,685 bytes; GBDT trees: 189 (median of the GroupCV inner-CV choices for the photo model), depth 3; scikit-learn 1.6.1, numpy 2.1.3
- Selection (per outer fold and for the final model): `n_trees` = argmin of the MEAN inner-CV staged log-loss curve; blend weight on the logistic model chosen from [0.25, 0.5, 0.75, 1.0] (floor 0.25) on pooled cross-fitted inner OOF logits; Platt fit on the same pooled OOF logits and kept only if its cross-fitted inner log-loss beats the uncalibrated blend, otherwise identity (a=0, b=1).
- Final model: w_linear=0.25, Platt a=0.0, b=1.0 (platt_used=false; inner log-loss raw 0.638235 vs Platt 0.63874)
- Photo features: each listing's first photo (`<PetID>-1.jpg`), EXIF-transposed and area-averaged to <= 64 px; listings with Photo Count > 0 but no loaded photo (and browser listings without an upload) use these training-median metrics: res_adequacy 0.3750, aspect_balance 0.7381, luminance 0.4718, exposure 0.8579, contrast 0.4267, dynamic_range 0.6798, sharpness 0.4342, edge_density 0.4815, center_vibrancy 0.1718. With Photo Count 0 all photo features are 0 and uploads are ignored (every Photo Count 0 training listing had no photo)
- Text vocabulary: top 2500 terms; a term is eligible only if listings from >= 25 distinct rescuers inside the training fold use it (hard floor on real data; drops personal sign-offs, names and contact fragments). Set for privacy, not tuned on CV.
- Native sklearn vs exported-JSON max |dp| (500 rows): 6.160e-09
- CV tree counts (no-photo stage): plain [288, 321, 224, 253, 327], group [219, 174, 146, 193, 174]
- CV tree counts (photo stage): plain [292, 217, 401, 269, 430], group [248, 166, 199, 189, 171]
- Blend weights (no-photo stage): plain [0.25, 0.25, 0.25, 0.25, 0.25], group [0.25, 0.25, 0.25, 0.25, 0.25]

## Ablation

| Stage | PlainCV ROC-AUC | PlainCV Macro-F1 | PlainCV Acc | PlainCV Brier | PlainCV ECE | GroupCV ROC-AUC | GroupCV Macro-F1 | GroupCV Acc | GroupCV Brier | GroupCV ECE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1 baseline (25-feature tabular+readability logistic) | 0.6465 | 0.6077 | 0.6084 | 0.2341 | 0.0085 | 0.6439 | 0.6051 | 0.6058 | 0.2348 | 0.0089 |
| + tabular domain interactions (logistic) | 0.6670 | 0.6215 | 0.6216 | 0.2290 | 0.0036 | 0.6639 | 0.6200 | 0.6202 | 0.2300 | 0.0053 |
| + description NLP (word/char TF-IDF logit + EN/MS/ZH care cues) | 0.6849 | 0.6361 | 0.6362 | 0.2241 | 0.0066 | 0.6700 | 0.6232 | 0.6233 | 0.2284 | 0.0072 |
| + compact GBDT + calibrated blend (v2 export) | 0.7041 | 0.6459 | 0.6459 | 0.2184 | 0.0046 | 0.6858 | 0.6368 | 0.6370 | 0.2240 | 0.0077 |
| + real historical image-quality features | 0.7074 | 0.6490 | 0.6490 | 0.2175 | 0.0034 | 0.6894 | 0.6382 | 0.6384 | 0.2231 | 0.0088 |

## Per-fold calibration (outer validation folds)

Calibration slope = logistic-regression slope of the outcome on logit(p); 1 is ideal, > 1 means the predictions are under-confident (too close to 0.5).

Per-fold rows for the photo stage were not recorded by this run (only its pooled metrics below and the ablation row above); the table shows the no-photo `full` stage from the same folds.

No-photo `full` stage:

| CV | Fold | n_trees | w_linear | Platt used | Platt a | Platt b | ECE | Calibration slope | Mean pred | Observed rate |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|
| plain | 1 | 288 | 0.25 | false | 0.0 | 1.0 | 0.0152 | 1.0877 | 0.4990 | 0.4973 |
| plain | 2 | 321 | 0.25 | false | 0.0 | 1.0 | 0.0208 | 1.0373 | 0.4981 | 0.4972 |
| plain | 3 | 224 | 0.25 | false | 0.0 | 1.0 | 0.0104 | 1.0216 | 0.4948 | 0.4973 |
| plain | 4 | 253 | 0.25 | false | 0.0 | 1.0 | 0.0089 | 1.0437 | 0.4942 | 0.4973 |
| plain | 5 | 327 | 0.25 | false | 0.0 | 1.0 | 0.0256 | 1.0610 | 0.5046 | 0.4973 |
| group | 1 | 219 | 0.25 | false | 0.0 | 1.0 | 0.0222 | 0.8739 | 0.4934 | 0.4973 |
| group | 2 | 174 | 0.25 | false | 0.0 | 1.0 | 0.0093 | 1.0164 | 0.4973 | 0.4972 |
| group | 3 | 146 | 0.25 | false | 0.0 | 1.0 | 0.0238 | 0.8859 | 0.5044 | 0.4973 |
| group | 4 | 193 | 0.25 | false | 0.0 | 1.0 | 0.0170 | 1.0992 | 0.4827 | 0.4973 |
| group | 5 | 174 | 0.25 | false | 0.0 | 1.0 | 0.0476 | 1.4906 | 0.5021 | 0.4973 |

Pooled OOF calibration slope: v1 plain 0.972, group 0.9493; v2 (photo stage) plain 1.0267, group 1.0681.

## Subgroup error analysis (threshold 0.5)

v2 columns use the photo (`full_image`) stage.

| CV | Subgroup | Count | Observed slow rate | v1 error | v2 error | v1 mean pred | v2 mean pred | v1 AUC | v2 AUC |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| plain | `speed_3` | 3259 | 1.0000 | 0.5361 | 0.5020 | 0.4966 | 0.5044 | -- | -- |
| plain | `speed_4` | 4197 | 1.0000 | 0.3488 | 0.2435 | 0.5558 | 0.6072 | -- | -- |
| plain | `no_photo` | 341 | 0.7243 | 0.2698 | 0.2845 | 0.7243 | 0.7230 | -- | -- |
| plain | `dog` | 8132 | 0.5365 | 0.3887 | 0.3464 | 0.5368 | 0.5391 | 0.6483 | 0.7143 |
| plain | `cat` | 6861 | 0.4508 | 0.3950 | 0.3564 | 0.4509 | 0.4496 | 0.6308 | 0.6886 |
| group | `speed_3` | 3259 | 1.0000 | 0.5361 | 0.5253 | 0.4968 | 0.4993 | -- | -- |
| group | `speed_4` | 4197 | 1.0000 | 0.3531 | 0.2664 | 0.5539 | 0.5861 | -- | -- |
| group | `no_photo` | 341 | 0.7243 | 0.2669 | 0.2786 | 0.7251 | 0.7111 | -- | -- |
| group | `dog` | 8132 | 0.5365 | 0.3915 | 0.3593 | 0.5364 | 0.5336 | 0.6455 | 0.6920 |
| group | `cat` | 6861 | 0.4508 | 0.3973 | 0.3644 | 0.4508 | 0.4534 | 0.6277 | 0.6751 |

## Reproduce

```sh
uv venv .venv && uv pip install --python .venv/bin/python numpy scipy scikit-learn pillow
.venv/bin/python competitions/petfinder-ai-fur-good/src/v2_train.py --export-web-bundle \
  --report-md competitions/petfinder-ai-fur-good/docs/v2_cv_report.md
```

Photo features are trained automatically when `train_images/` sits next to `train.csv` (or is attached on Kaggle). The shipped trees come from scikit-learn `GradientBoostingClassifier`, so local and Kaggle runs share one backend.
