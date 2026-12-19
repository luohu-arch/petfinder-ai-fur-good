# Historical Dataset Setup Guide (`PetFinder.my - AI Fur Good`)

> **Compliance reminder**: All Kaggle logins, rule acceptances, and dataset
> downloads must be performed manually by the human owner. Never scrape,
> crawl, or send automated requests to live `petfinder.my`.

## Step 1: Join Competition & Accept Rules (Human Action)

1. Log in manually to your single Kaggle account in your browser.
2. Open the competition page:
   `https://www.kaggle.com/competitions/petfinder-ai-fur-good`
3. Read the official rules and click **Join Competition / Accept Rules**.
4. Review the **Data** tab to verify the exact historical PetFinder.my dataset
   files permitted for this competition (typically the historical PetFinder.my
   Adoption Prediction tabular CSVs and optional training images/metadata).

## Step 2: Download Permitted Historical Dataset(s)

Download the official historical dataset archive(s) via the Kaggle web UI (or
your personal local Kaggle CLI after manually accepting rules) and extract them
into the gitignored raw-data directory:

```text
competitions/petfinder-ai-fur-good/
└── data/
    └── raw/
        ├── train.csv                 # Required: historical PetFinder.my training table
        ├── breed_labels.csv          # Optional lookup table
        ├── color_labels.csv          # Optional lookup table
        ├── state_labels.csv          # Optional lookup table
        └── train_images/             # Optional: historical pet images for offline quality metrics
```

Create the directory if it does not exist yet:

```sh
mkdir -p competitions/petfinder-ai-fur-good/data/raw
```

> **Note**: `data/raw/` is listed in `.gitignore`. Never commit raw competition
> datasets or `kaggle.json` to git.

## Step 3: Expected Core Columns in `train.csv`

The pipeline validates the standard historical PetFinder.my schema:

- Identifiers (guarded & stripped before modeling): `PetID`, `Name`, `RescuerID`
- Tabular features: `Type`, `Age`, `Breed1`, `Breed2`, `Gender`, `Color1`,
  `Color2`, `Color3`, `MaturitySize`, `FurLength`, `Vaccinated`, `Dewormed`,
  `Sterilized`, `Health`, `Quantity`, `Fee`, `State`, `VideoAmt`, `PhotoAmt`
- Text column: `Description`
- Target column: `AdoptionSpeed` (integer `0`–`4`; mapped to `high_urgency = 1`
  for `AdoptionSpeed >= 3`, `0` otherwise)
- Optional pre-extracted image-quality columns (if joined offline from
  `train_images/`): `ImageBrightness`, `ImageSharpness`, `ImageAspectRatio`

## Step 4: Verify Local Pipeline on Real Data

Once `competitions/petfinder-ai-fur-good/data/raw/train.csv` is in place, run
from the repository root:

```sh
python3 competitions/petfinder-ai-fur-good/src/model_pipeline.py
```

When `data/raw/train.csv` exists, the CLI automatically loads the real CSV
(`data_source: real_csv`, `is_synthetic: false`) and prints:

- Out-of-fold Stratified K-Fold CV metrics (Macro-F1, Accuracy, ROC-AUC, Brier
  score, Log Loss, Calibration ECE) vs the Majority Prior baseline
- Subgroup error analysis and top-confident misclassifications

To export compact classical model weights for the Week-3 static web prototype:

```sh
python3 competitions/petfinder-ai-fur-good/src/model_pipeline.py \
  --export-weights competitions/petfinder-ai-fur-good/data/raw/model_weights.json
```
