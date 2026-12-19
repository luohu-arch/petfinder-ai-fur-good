# v2 Cross-Validation Report (auto-generated from the v2 training run)

Official historical Kaggle `train.csv` (14,993 listings, 5,595 rescuers). Target: `AdoptionSpeed >= 3`. 5-fold OOF, seed 42; identical outer folds for every row. GroupCV: zero shared `RescuerID` between train and validation (asserted for outer and inner folds).

- `local_train_images_present: false` / `image_features_trained: false`
- Exported `web/data/model_weights.json`: 103,049 bytes; GBDT trees: 87 (median GroupCV early-stopping count), depth 3; blend weight on logistic: 0.0; Platt a=0.0183, b=0.9875
- Text vocabulary: top 2500 terms; a term is eligible only if it appears in listings from >= 25 distinct rescuers inside the training fold (drops personal sign-offs, names and contact fragments). This threshold was set for privacy, not tuned on CV.
- Native sklearn vs exported-JSON max |Δp| (500 rows): 2.644e-09
- CV tree counts: plain [368, 408, 273, 174, 218], group [276, 108, 87, 80, 84]; blend weights: plain [0.0, 0.25, 0.0, 0.0, 0.0], group [0.0, 0.0, 0.0, 0.25, 0.25]

## Ablation

| Stage | PlainCV ROC-AUC | PlainCV Macro-F1 | PlainCV Acc | PlainCV Brier | PlainCV ECE | GroupCV ROC-AUC | GroupCV Macro-F1 | GroupCV Acc | GroupCV Brier | GroupCV ECE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1 baseline (25-feature tabular+readability logistic) | 0.6465 | 0.6077 | 0.6084 | 0.2341 | 0.0085 | 0.6439 | 0.6051 | 0.6058 | 0.2348 | 0.0089 |
| + tabular domain interactions (logistic) | 0.6670 | 0.6215 | 0.6216 | 0.2290 | 0.0036 | 0.6639 | 0.6202 | 0.6204 | 0.2300 | 0.0054 |
| + description NLP (word/char TF-IDF logit + EN/MS/ZH care cues) | 0.6849 | 0.6362 | 0.6362 | 0.2241 | 0.0067 | 0.6698 | 0.6226 | 0.6227 | 0.2285 | 0.0072 |
| + compact GBDT + calibrated blend (v2 export) | 0.7060 | 0.6471 | 0.6472 | 0.2178 | 0.0016 | 0.6833 | 0.6351 | 0.6352 | 0.2254 | 0.0219 |
| + real historical image-quality features | n/a (no local `train_images/`) | -- | -- | -- | -- | -- | -- | -- | -- | -- |

## Subgroup error analysis (threshold 0.5)

| CV | Subgroup | Count | Observed slow rate | v1 error | v2 error | v1 mean pred | v2 mean pred | v1 AUC | v2 AUC |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| plain | `speed_3` | 3259 | 1.0000 | 0.5361 | 0.5026 | 0.4966 | 0.5061 | -- | -- |
| plain | `speed_4` | 4197 | 1.0000 | 0.3488 | 0.2485 | 0.5558 | 0.6080 | -- | -- |
| plain | `no_photo` | 341 | 0.7243 | 0.2698 | 0.2845 | 0.7243 | 0.7106 | -- | -- |
| plain | `dog` | 8132 | 0.5365 | 0.3887 | 0.3451 | 0.5368 | 0.5391 | 0.6483 | 0.7135 |
| plain | `cat` | 6861 | 0.4508 | 0.3950 | 0.3620 | 0.4509 | 0.4497 | 0.6308 | 0.6858 |
| group | `speed_3` | 3259 | 1.0000 | 0.5357 | 0.5180 | 0.4968 | 0.5015 | -- | -- |
| group | `speed_4` | 4197 | 1.0000 | 0.3531 | 0.2669 | 0.5539 | 0.5753 | -- | -- |
| group | `no_photo` | 341 | 0.7243 | 0.2669 | 0.2815 | 0.7251 | 0.6671 | -- | -- |
| group | `dog` | 8132 | 0.5365 | 0.3917 | 0.3641 | 0.5364 | 0.5324 | 0.6454 | 0.6855 |
| group | `cat` | 6861 | 0.4508 | 0.3972 | 0.3657 | 0.4508 | 0.4621 | 0.6276 | 0.6685 |

## Reproduce

```sh
uv venv .venv && uv pip install --python .venv/bin/python numpy scipy scikit-learn pillow lightgbm
.venv/bin/python competitions/petfinder-ai-fur-good/src/v2_train.py --export-web-bundle
```

LightGBM is optional and not used: the shipped trees come from scikit-learn `GradientBoostingClassifier` so local and Kaggle runs share one backend.
