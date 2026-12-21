# v4 Design & Promotion Gate: int8 Micro-CNN Student + Shelter Impact UX

> Status: **promoted after the real Kaggle GPU T4 x2 run.** The gate decided
> `PROMOTE_V4_STUDENT` with 10 of 10 checks passed (`docs/v4_promotion_gate.json`), and
> `web/data/model_weights.json` is now the `v4_student` bundle (157,912 bytes; student
> 27,072 bytes int8 JSON; native vs exported max |dp| 7.201e-09). Paired RescuerID
> GroupCV on the same folds and text logits (`docs/v4_cv_report.md`): `v3_cover`
> ROC-AUC 0.6895 / Macro-F1 0.6398 / Brier 0.2230 / ECE 0.0089 -> `v4_student` 0.6907 /
> 0.6449 / 0.2227 / 0.0063 (5-bin ECE; the 10-bin subgroup audit in
> `docs/fairness_audit_v4.md` gives 0.0146 for the same predictions). The previous
> `v3_cover` bundle (137,596 bytes, PlainCV 0.7080 / GroupCV 0.6895) is on `main` and in
> git history. Every number in this document marked *synthetic* comes from offline CPU
> verification on generated data and is **not** a competition result.

License: documentation CC BY 4.0, code MIT.

## 1. Why a student

The v3 T4 x2 run showed a server-only frozen `MobileNetV3-Small` teacher at GroupCV
**0.7001**, i.e. +0.0106 over the deployed `v3_cover` (0.6895). The teacher (a full ImageNet
backbone at 224x224) cannot ship to the browser under the 250 KB budget, and the v3
"distilled" stage (soft labels into the GBDT/logistic student, no pixels) did not beat
`v3_cover` (GroupCV 0.6854). v4 tries the next step: a pixel-level student small enough
to run in the page.

## 2. Micro-CNN student (`src/micro_cnn.py`, `web/micro_cnn.js`)

| Item | Value |
|---|---|
| Input | 64x64 RGB cover photo; exact integer box-average "squash" with round-half-up (identical Python `squash_area_rgb` / JS `squashAreaRgb`, tested bit-exact) |
| Layers | stem 3x3/2 conv (16) -> [depthwise 3x3/2 + pointwise 1x1] x 3 (32, 64, 128) -> global average pool -> 128-d embedding -> 1 logit; ReLU everywhere, no batch norm |
| Size | 12,673 exported parameters, 900,224 MACs per image; int8 per-output-channel symmetric weights (base64) + float scales/biases (9 significant digits): **about 27 KB JSON** (budget 200,000 B) |
| Training-only head | a linear projection to the teacher's PCA space (never exported) |
| Browser forward | pure JS, Float64, zero dependencies; Node benchmark mean **about 0.9 ms**, p95 under 1 ms per 64x64 image (budget 25 ms) |
| Python vs JS | max abs logit error **about 3e-16** on trained weights (budget 1e-5); embeddings agree to about 2e-16 |

Training: numpy forward + manual backward (finite-difference gradient check < 1e-4
relative) + Adam, coupled L2 on weights, LR x0.3 after 2/3 of the epochs, horizontal
flips. On a GPU the optional torch trainer (`v4_distill.train_student_torch`) mirrors
the same initialization, layout, loss, L2 and LR schedule; it is converted back to the
numpy layout and must agree with the numpy float forward to 1e-3 or it raises, and any
torch failure falls back to the tested numpy trainer. Whatever trainer runs, every
logit used for evaluation comes from the **exported int8 model** through
`micro_cnn.reference_forward`, which is exactly what the browser runs.

Loss per photo: `BCE(logit, label) + 1.0 * MSE(projection, teacher PCA target)`.

## 3. Distillation pipeline (`src/v4_distill.py`)

1. **One decode per photo** (`extract_photo_set`): for every listing with
   `PhotoAmt > 0`, `<PetID>-1.jpg` .. `-5.jpg` (46,503 photos in the official data) are
   decoded once (EXIF-aware), giving the 64x64 student input, the v2.1 cover quality
   metrics (cover = first decodable photo), and a frozen-teacher embedding (576-d,
   torchvision `MobileNetV3-Small` with `weights=None` filled from a LOCAL `.pth`; no
   downloads). `PhotoAmt <= 0` rows are never read, so a stray `-1.jpg` cannot leak
   in. PetID is a file key only.
2. **Outer RescuerID-grouped stratified 5-fold CV**, zero shared rescuers asserted on
   every outer and inner split. Inside each training fold:
   * teacher targets: standardize -> PCA(16) -> unit variance, fit on training-fold
     photos only (label-free); PCA uses the 576 x 576 covariance eigendecomposition
     (same axes as an SVD, deterministic signs) instead of a dense (N, 576) SVD;
   * students: one per inner fold (the same `v2_train.inner_splits` folds the stacker
     uses) to give out-of-fold logits for training rows, plus one on the full training
     fold to score validation rows: 6 students per outer fold, 30 per scheme;
   * feature `student_cnn_logit` = int8 cover logit; `PhotoAmt > 0` without a decodable
     cover -> training-fold median; `PhotoAmt <= 0` -> 0.0 (same rule in
     `v4_distill.student_feature_value` and `fur_good_v3.js studentFeatureValue`);
   * stack: the unchanged v3 linear + GBDT + blend + Platt (`v2_train.fit_full_stack`)
     on `v3_cover` features + `student_cnn_logit`;
   * paired baseline: `v3_cover` is re-fit on the same folds with the same text logits.
3. **Final candidate**: text model, students and stack re-fit on all rows (inner OOF
   for the stacker), exported as a schema-`3.1` bundle (v3 format + a `student_cnn`
   block, so the existing engines read it) and checked for native-vs-exported parity
   (`<= 1e-6`; synthetic runs: about 3e-9).

T4 x2: when two GPUs are visible the independent student trainings of a fold run one
per GPU (thread pool); the teacher embeds on `cuda:0`.

## 4. Fail-closed promotion gate (`v4_distill.promotion_gate`)

The notebook writes a deployable `web_data_v4/model_weights.json` **only if every check
passes**; a missing, non-numeric, NaN or boolean value fails its check, and any pipeline
exception rejects promotion. Otherwise only `v4_candidate/v4_promotion_gate.json` and
`v4_cv_report.md` are written, and the previous bundle stays deployed.

| Check | Rule |
|---|---|
| `real_kaggle_data` | `is_synthetic is False` and `data_source == "kaggle_historical_csv"` |
| `teacher_embeddings_present` | frozen MobileNetV3-Small embeddings were extracted |
| `enough_real_covers` | at least 10,000 listings with a decoded cover (official data: 14,652) |
| `zero_rescuer_overlap` | max shared RescuerIDs between train and validation = 0 |
| `group_auc_strictly_above_v3_cover` | v4 GroupCV ROC-AUC **> 0.6895** (equal fails) |
| `beats_same_run_v3_cover` | paired same-fold v3_cover: AUC higher, Brier not worse, ECE within +0.002 |
| `student_under_200kb` | int8 student JSON < 200,000 B |
| `bundle_under_250kb` | full v4 bundle < 250,000 B |
| `export_parity` | native vs exported max abs probability diff <= 1e-6 |
| `trainer_ok` | a trainer finished (torch self-check passed, or numpy reference) |

Defence in depth: the exported bundle records `metadata.v4_gate`; `write_outputs`
refuses to write a bundle whose own metadata does not say `promoted: true`; the browser
(`shelter_v4.js studentStatus`) only runs the student for a non-synthetic Kaggle bundle
whose `v4_gate.promoted` is true with `group_auc > 0.6895`; and a repo test fails if any
file in `web/data/` carries a student without a passed gate. `bundle_bytes` in the gate
summary and report is measured on the final serialized bundle, after `metadata.v4_gate`
is attached (the gate is re-evaluated on that size and fails closed if it is unstable).

## 5. Kaggle T4 x2 notebook (`notebooks/petfinder_v4_micro_cnn_student_t4.ipynb`)

Built by `scripts/build_v4_notebook.py` (`--check` rc=0: the committed notebook equals
a fresh build, all code cells parse and compile, **0 undefined names** by symtable
analysis, all 12 embedded `src/` payloads decode to the current files, no home paths,
emails, URLs, `pip install` or pretrained downloads). The human owner runs it once:
GPU T4 x2, Internet off, attach `petfinder-adoption-prediction` and a dataset holding
`mobilenet_v3_small*.pth`, Save & Run All. Env knobs: `FUR_GOOD_V4_EPOCHS` (default 10),
`FUR_GOOD_V4_BATCH` (256), `FUR_GOOD_V4_TRAINER` (`auto|torch|numpy`),
`FUR_GOOD_V4_PLAIN=1` to add PlainCV, `FUR_GOOD_VISION_WEIGHTS` to pin the weights file.
Without Kaggle data it runs a tagged `SYNTHETIC_VERIFICATION_ONLY` smoke test (synthetic
JPEGs + a mock teacher) that the gate always rejects; that path is executed by the test
suite and never touches `web/data/`.

Synthetic verification run (240 rows, 549 synthetic photos, CPU numpy trainer, 2
epochs): GroupCV zero overlap; 30 student trainings; candidate student 27,188 B; bundle
about 61 KB; parity about 3e-9; decision **KEEP_V3_COVER** (`real_kaggle_data` and
`enough_real_covers` fail by design). These are pipeline checks, not results.

## 6. Shelter impact UX (`web/shelter_v4.js`, sections 6 and 7 of `web/index.html`)

* **Best Cover Picker**: drag-and-drop or choose 2-5 photos; each is read with a blob URL
  and Canvas (never uploaded), scored as the cover with the loaded bundle and the
  listing's own form fields, then ranked by estimated slow-adoption risk with the lift vs
  photo #1 and localized retake tips. The status line states which model produces the
  scores. With the promoted bundle it reads "Micro-CNN student active: this bundle
  passed the T4 RescuerID GroupCV gate (AUC 0.6907 > 0.6895; same-fold v3_cover
  0.6895)". Any bundle without a passed gate falls back to the "pending the Kaggle T4
  RescuerID GroupCV gate" wording and never runs the student. `PhotoAmt <= 0` guard: the
  model ignores photos, so ranking falls back to heuristic quality with an explanation.
* **EN / BM toggle**: switches section headings, form labels, buttons, coaching tips
  (all counterfactual and rewrite keys, rewrite deltas and language names), photo
  warnings and meter names, the main-form album coach, the picker (including its
  capped / skipped-file notes, kept as message keys and re-formatted on every switch),
  and the CSV triage status, table and export (headers, tiers, flags, checklist). Scores
  never change with language; switching back restores the exact English text.
* **Batch Shelter CSV Triage**: local CSV (<= 2 MB, <= 2,000 rows, official PetFinder.my
  column names) scored in the tab; `RescuerID`, `PetID` and `AdoptionSpeed` columns are
  ignored and never displayed; rows are sorted by risk, flagged `HIGH RETENTION RISK` at
  the bundle's high threshold (0.65), with the top 3 counterfactual edits as a checklist.
  The downloadable CSV prefixes any cell whose first (or first non-whitespace) character
  is `=`, `+`, `-`, `@`, tab, CR or LF with `'`, turns embedded tabs, CRs and LFs into
  spaces (so no line inside a cell can start a formula), and RFC 4180-quotes the rest.
  An invalid or oversized upload clears the table and disables the download button.
  Every value is rendered with `textContent`.
* **Security**: the CSP is unchanged (`script-src 'self'`, no `'unsafe-inline'`, no
  inline handlers or styles); the new scripts contain no `fetch`, XHR, URLs, `eval`,
  storage or non-empty `innerHTML`.

## 7. Known limitations

* The real gain is small (+0.0012 GroupCV ROC-AUC; the student leads on 3 of 5 folds).
  The 64x64 input discards detail the 224x224 teacher (0.7001) sees, and the cover-only
  feature ignores albums.
* The subgroup audit flags smaller cohorts: breed1 Domestic Long Hair (AUC 0.6127),
  Siamese (AUC 0.6320, ECE 0.1464) and Persian (AUC 0.6062, ECE 0.1307); state Perak
  (AUC 0.6355) and Negeri Sembilan, Melaka, Kedah and Pahang (ECE 0.1046-0.1462).
  Terengganu, Sabah, Kelantan, Sarawak and Labuan are suppressed (n < 50).
* Browser canvas decoding (colour management, EXIF handling) can differ slightly from
  Pillow, so the student input in the page is close to, not bit-identical with, the
  training input; the parity guarantee is on identical pixel buffers.
* `web/micro_cnn.js` fails closed like Python's `dequantize`: `decode` checks the exact
  canonical layer order, shapes and channel continuity; `forward` rejects non-finite
  pixels; `squashAreaRgb` rejects non-finite or non-positive dimensions.
* The main-form photo status line ("Analyzed locally in ... ms") and the donation /
  pledge simulator cards stay English-only (unchanged from v3).
* The main listing form runs the student on its cover upload (Photo #1) only when the
  loaded bundle passed the gate, exactly as the Best Cover Picker does; with no upload
  it feeds the training-median student logit, and Photo Count 0 feeds 0.

## 8. v4.1 judge polish (no model change)

* **Fixes**: an inline SVG `data:` favicon (allowed by `img-src 'self' data:`) removes the
  `/favicon.ico` 404 (Item 38 N4); `.card` and every `.grid-2` / `.form-grid` /
  `.kpi-grid` child get `min-width: 0`, so wide BM table headers scroll inside
  `.table-scroll` instead of widening the page at 390 px (N5).
* **Section 8, Shelter Cost-Sensitivity Calculator** (`web/judge_v41.js`): slider and
  number input for 100-10,000 pets per month (plain decimals only; anything else resets
  to 1,000, out-of-range values clamp, with a localized note). It compares $0 edge
  inference with an always-on server GPU ($0.35 / hour x 730 h, assumed) and a per-call
  cloud VLM (the low-cost tier of `src/cost_model.py`, about $0.00083 per call + $5
  backend) and prints every formula line. Prices are labeled illustrative.
* **Section 9, Shelter Action Card (Save as PDF)**: a one-page A4 digital staff checklist for the pet in
  the form (care steps not yet marked Yes, photo and description targets, the top three
  model tips, the risk shown on the page). `@media print` hides everything else so the
  browser's Save as PDF gives exactly one A4 page. It is a browser-local staff checklist:
  no print service, merchandise, warehousing or shipping.
* **Fairness audit** (`src/fairness_audit.py`): GroupCV subgroup ROC-AUC / Macro-F1 /
  Brier / 10-bin ECE for species, breed group, top breeds, age band, state and rescuer
  listing volume, with a minimum-sample guard (n >= 50; ROC-AUC needs >= 5 per class).
  RescuerID values are bucketed and never printed. The T4 notebook also writes
  `v4_candidate/oof_predictions.csv` (`PetID,y_true,y_prob` from the v4_student GroupCV OOF;
  no RescuerID or text; malformed / duplicate PetIDs, bad labels or probabilities fail closed)
  for `--oof-csv`, whatever the gate decides.
* **Drafts**: `docs/v4_writeup_draft.md` (under 1,500 words) and
  `docs/v4_video_storyboard.md` (150 s) now quote the real T4 numbers verbatim from
  `docs/v4_cv_report.md`, `docs/v4_promotion_gate.json` and
  `docs/fairness_audit_v4.{json,md}`; `tests/test_v41.py` checks every decimal against
  those files.
