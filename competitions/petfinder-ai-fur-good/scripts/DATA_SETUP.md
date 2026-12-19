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

The pipeline validates the standard historical PetFinder.my schema (BOM-safe
`utf-8-sig`):

- Identifiers (guarded & stripped before modeling): `PetID`, `Name`, `RescuerID`
  (`RescuerID` is used solely as the group split key in `RescuerID`-grouped CV)
- Tabular features: `Type`, `Age`, `Breed1`, `Breed2`, `Gender`, `Color1`,
  `Color2`, `Color3`, `MaturitySize`, `FurLength`, `Vaccinated`, `Dewormed`,
  `Sterilized`, `Health`, `Quantity`, `Fee`, `State`, `VideoAmt`, `PhotoAmt`
- Text column: `Description`
- Target column: `AdoptionSpeed` (integer `0`–`4`; mapped to `high_urgency = 1`
  for `AdoptionSpeed >= 3`, `0` otherwise)
- Optional pre-extracted image-quality columns (if joined offline from
  `train_images/`): `ImageBrightness`, `ImageSharpness`, `ImageAspectRatio`.
  When absent in tabular-only `train.csv`, image features are automatically
  excluded (`image_features_trained: false`) so web photo sliders/Canvas stay
  strictly advisory.

## Step 4: Verify Local Pipeline & Export Final Web Weights

Once `competitions/petfinder-ai-fur-good/data/raw/train.csv` is in place, run
from the repository root:

```sh
python3 competitions/petfinder-ai-fur-good/src/model_pipeline.py
```

When `data/raw/train.csv` exists, the CLI automatically loads the real CSV
(`data_source: kaggle_historical_csv`, `is_synthetic: false`) and prints both
plain Stratified K-Fold and `RescuerID`-grouped Stratified K-Fold CV metrics
plus subgroup error analysis.

To export synchronized `web/data/model_weights.json`, `web/data/cost_summary.json`,
and `web/data/fallback_bundle.js` (automatically clearing the synthetic demo
banner in `web/index.html`):

```sh
python3 competitions/petfinder-ai-fur-good/src/export_weights.py
```

## v2 photo-quality features (`train_images/`)

If `data/raw/train_images/` (official historical photos, `<PetID>-1.jpg`) is
present, `src/v2_train.py` loads each listing's first photo with Pillow and
trains the photo-quality features, writing `image_features_trained: true`.
PetID is used only to locate the file and is never a feature. Without the
folder the export records `local_train_images_present: false` and
`image_features_trained: false`. On Kaggle, the standalone notebook detects
`/kaggle/input/petfinder-adoption-prediction/train_images/` automatically.
