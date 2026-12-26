# Static Web Prototype: PetFinder.my - AI Fur Good

Ultra-low-cost, zero-server-inference static web prototype targeting both the
Main Track and the **$5,000 Budget Deployment Award** (~$1.50 / 1,000 MAU
including free-tier edge webhook & Turnstile anti-abuse assumption).

## Features

1. **Shelter Listing Urgency & Quality Optimizer (v4_student)**: Runs the promoted
   schema-3.1 `v4_student` bundle (`data/model_weights.json`, 157,912 bytes: the
   `v3_cover` multilingual TF-IDF text logit + logistic + compact GBDT plus the
   int8 Micro-CNN cover logit, 27,072-byte student; native vs exported max
   `|dp|` 7.201e-09) entirely client-side via `fur_good_v2.js` + `fur_good_v3.js`,
   with Python-vs-JS parity `<= 1e-12` across ASCII, CJK, Malay and emoji text.
   Edits re-score instantly. Ranked tips come from real counterfactual model
   deltas. Any local photo is analyzed on a Canvas (never uploaded) and shown
   as quality meters plus retake tips. The shipped bundle is photo-trained
   (`image_features_trained: true`, `album_features_trained: false`; 14,652 of
   14,993 historical listings with a decoded cover from the Kaggle GPU T4 x2
   run). Paired RescuerID GroupCV on the same folds (`../docs/v4_cv_report.md`):
   `v3_cover` ROC-AUC `0.6895` / Macro-F1 `0.6398` / Brier `0.2230` / ECE
   `0.0089` -> `v4_student` `0.6907` / `0.6449` / `0.2227` / `0.0063` (5-bin ECE;
   the 10-bin subgroup audit `../docs/fairness_audit_v4.md` gives `0.0146` for the
   same predictions and flags smaller breed / state cohorts). Gate:
   `PROMOTE_V4_STUDENT`, 10/10 checks. With Photo Count >= 1 the cover photo's
   metrics and its Micro-CNN logit re-score the listing live; with Photo Count 0 the
   meters update but the estimate does not (no Photo Count 0 training listing
   had a photo). Uploading never edits Photo Count. With a bundle trained
   without photos, the meters are heuristic coaching only and do not change the
   probability. A model card section shows the v1 -> v2/v3 ablation and
   RescuerID GroupCV metrics.
   **v3 engine (`fur_good_v3.js`, loaded after `fur_good_v2.js`)** scores both
   v2 and v3 bundles (a v2 bundle scores exactly as before) and adds: 1-5 photo
   uploads with album aggregation mirrored from `src/image_quality.py` (the
   first photo is the cover; Photo Count 0 keeps every photo feature at 0); a
   **Cover Photo Recommender** that re-scores each photo as Photo #1 and shows
   which one to promote and the expected lift (heuristic quality only when the
   model cannot use photos); and a **multilingual Shelter Listing Coach** that
   proposes English / Malay / Chinese rewrite lines (care status only from
   fields marked Yes) with exact model deltas and an "append" button. Python-vs-JS
   parity is tested at `<= 1e-12` (observed `7.1e-15`).
2. **Pure-Digital Care Micro-Sponsorship Card**: Explicitly labeled
   `[SIMULATED PAYMENT HOOK -- Demo Mode]`, zero physical merchandise or
   shipping, with transparent cost-to-shelter allocation math charging gateway
   fees on both donor and sponsor-match rails.
3. **Anti-Abuse & Bot Protection Rule Demo**: Interactive browser demonstration
   of the sliding-window rate limiter, hidden honeypot trap, duplicate pledge
   fingerprint check, high-amount anomaly flag, and HTML/script sanitizer
   designed to run at the edge (e.g., free-tier Cloudflare Workers + Turnstile
   per-IP protection) in production.
4. **Embedded 1,000-MAU Cost & Margin Dashboard**: Renders
   `data/cost_summary.json` comparing Static-Cached Classical ML, Serverless
   Classical API, Low-Cost Multimodal LLM API, and Premium Multimodal LLM API
   Chain like-for-like (including edge webhook/anti-abuse and both donor-only
   and with-match margins).

5. **v4 Shelter Impact add-ons (`micro_cnn.js` + `shelter_v4.js`)**, all
   zero-upload and rendered with `textContent` only:
   - **Best Cover Picker** (section 6): drag-and-drop or choose 2-5 photos of the
     same pet; each is scored locally as the cover with the loaded bundle and the
     listing's form fields, ranked by estimated slow-adoption risk with the lift
     vs photo #1. The status line says which model scores: with the shipped
     bundle the int8 **Micro-CNN student** (27,072 bytes, about 1 ms per 64x64
     forward pass in JS) is active because the bundle passed the Kaggle T4
     RescuerID GroupCV gate (0.6907 > 0.6895). Any bundle without a passed gate
     never runs it. Photo Count 0 keeps the estimate photo-free.
   - **EN / BM toggle**: English / Bahasa Melayu labels, coaching tips, photo
     warnings, picker text and CSV export.
   - **Batch Shelter CSV Triage** (section 7): local CSV (PetFinder.my column
     names) scored in the tab, `HIGH RETENTION RISK` flags + top-3 improvement
     checklist, `RescuerID` / `PetID` ignored, and a downloadable CSV whose
     cells are guarded against spreadsheet formula injection.
   Design, training pipeline and the fail-closed gate:
   `../docs/v4_design_and_gate.md`.

6. **v4.1 judge add-ons (`judge_v41.js`)**, zero backend, zero upload, EN / BM:
   - **Shelter Cost-Sensitivity Calculator** (section 8): 100-10,000 pets per month
     (slider + number input, clamped, non-numeric input resets to 1,000), comparing $0
     edge inference vs an always-on server GPU vs a per-call cloud VLM with every
     formula line shown. Prices are illustrative assumptions printed on the page.
   - **Shelter Action Card (Save as PDF)** (section 9): a one-page A4 digital staff
     checklist for the pet in the form (care to-dos, photo / description targets, top
     three model tips), saved as a PDF by the browser; `@media print` lays out only the
     card. No print service, merchandise, warehousing or shipping.

## v5 (zero-GPU dual-student, EN / BM / 中文) — `v5/index.html`

The v5 app lives in `web/v5/` next to the untouched v4.1 page (`web/index.html`).

- **Model**: `data/model_weights_v5.json` — the sealed `fur_good_v5_edge_dual_student`
  bundle (`202,500 B` / 197.8 KB, SHA-256
  `6c277f7df1cab4df4076f5c7a87d723cf0617b59af6f55f989b06bc5a2a912aa`, 0/5,595 RescuerID and
  0/14,993 PetID strings). It holds two 160-tree depth-3 students plus shared priors and text
  vocabulary: `v5_student_listing_only` (Single Listing, shelter-free, GroupCV ROC-AUC 0.6954)
  and `v5_student` (Batch CSV Triage, shelter-aware, 0.7038; teacher 0.7072; paired v2 re-run
  0.6849). Regenerate it byte for byte with
  `python -B -W error ../scripts/export_v5_web_bundle.py --data <train.csv>`.
- **Engine**: `v5/v5_engine.js` mirrors `src/v5_cpu_model.score_exported_artifact`
  (float32 `Math.fround(x) <= threshold` splits, CPython Unicode tables in
  `v5/py_unicode_tables.js`). JS-vs-Python max |dz| on the 3,000 real Fold 1 rows is far below
  `1e-4` (`../tests/test_web_v5.mjs`).
- **UI**: 4 tabs (Single Listing · Photo & Poster Studio · Shelter Impact & RM Tracker ·
  Batch CSV Triage & Benchmarks), wiring the sealed Item 346 modules byte-identically
  (`i18n_v5.js`, `canvas_enhancer.js` + same-origin `canvas_enhancer_worker.js`,
  `poster_studio.js`, `rm_campaigns_simhash.js`) plus `i18n_v5_app.js` (app-shell strings,
  L13 zero-English-leakage `ok=true`). Strict CSP, no external URLs, CDNs, fonts or trackers.
- **Run**: `python3 -m http.server 8080` inside `web/`, then open `http://localhost:8080/v5/`
  (module scripts and the bundle fetch need HTTP; `file://` is not supported for v5).
- **Test**: `node ../tests/test_web_v5.mjs`.

### v5.2 (`v52/`, release candidate; GitHub Pages deploy pending)

The v5.2 app that `writeup/WRITEUP_V52.md` links as the live app, built beside the v5.1 app. Until the
owner deploys it, it runs locally only. `/v51/`, `/v5/` and `/` are not edited and stay live for rollback;
the in-app banner says exactly that ("The earlier version stays live at /v51/ for rollback"), so the app
and the Writeup no longer disagree about which version to use (Item 455 I-2). The sealed v5.1 bundle
(`data/model_weights_v51.json`, SHA-256 `bf84f90a4bc8`) is reused byte for byte. The offline cache keeps
its internal name `furgood-v52-preview-1` (not shown to users) so existing opt-in copies stay removable.

- **`v52/app_v52.js`** is generated from the frozen `v51/app_v51.js` by
  `python3 -B -W error ../scripts/build_v52_preview.py` (`--check` verifies it). It applies the
  Item 405 v5.1.1a hunks (N-2: re-announce the urgent alert after a language switch; N-3: settle
  in-flight Worker requests if a Worker crashes) plus preview wiring. N-1 (own-property guard on the
  English fallback) is in `v52/i18n_v52_app.js`.
- **Judge evidence tab**: each value is quoted from the sealed v5.1 engine constants or
  `writeup/WRITEUP_V51.md`, with a link to where it can be checked. Live checks: the bundle SHA-256
  recomputed in the browser, the number of requests to other websites, and the offline-copy state.
- **Accessibility**: Home/End keys on the tab list, a focus ring with at least 3:1 contrast, 44 px tabs
  and language buttons, the selected tab underlined (not colour alone), a focusable skip-link
  target, and reduced-motion and forced-colours support.
- **`v52/offline.html`**: an opt-in offline copy (`sw_v52.js`, scope `/v52/` only, files listed in
  `precache_v52.json`) with a five-minute drill, a readiness check (every file cached, and the cached bundle
  hash equals the pin), one-tap removal, and a data-flow privacy table.
- **Release-candidate fixes (Item 418 nits)**: N-1 `fmtInt` in `evidence_v52.js` is a linear formatter
  (no lookahead regex); N-2 one-tap removal deletes every `furgood-v52-*` cache directly and never re-reads
  the manifest, so a second tap while offline still ends in "removed" and no other cache is touched; N-3
  two build hunks name the CSV downloads `furgood-v52-ledger.csv` and `furgood-v52-triage.csv` (schema
  unchanged, `v51/app_v51.js` still frozen).
- **Test**: `node --test ../tests/test_web_v52.mjs`; `node ../scripts/verify_v52_chrome.mjs` (loopback
  only; includes the double offline Remove and the CSV names); `python3 -B -W error
  ../scripts/check_writeup_v52.py` (add `--launched` once the three `[[PENDING_V52_*]]` placeholders are
  filled); open `http://localhost:8080/v52/`.

### Rollback

The frozen v4.1 weights are kept verbatim twice: `data/model_weights.json` (still used by the
v4.1 page) and `data/model_weights_v4_1.json`, both SHA-256
`3776db3b243031c0a13760643f04d962824168796914a2af5abed78470df556b`. The v4.1 page and its
scripts are unchanged. To roll back a v5 launch, point links back to `index.html` (the v5 page
links to it as "Classic page"). To restore the v4.1 bundle anywhere, copy
`data/model_weights_v4_1.json` over `data/model_weights.json` and check the SHA-256.

## Run Locally

From the `competitions/petfinder-ai-fur-good/web` directory:

```sh
python3 -m http.server 8080
```

Then open `http://localhost:8080` in your browser.

> **Direct `file://` fallback**: If opened directly as `file://.../index.html`
> (where browsers block `fetch()`), the page lazily injects
> `data/fallback_bundle.js` (generated from the exact same exported JSON; only loaded when fetch fails) and
> displays an informational banner.
>
> **Fail-closed synthetic banner**: The synthetic verification warning banner
> and the `SYNTHETIC DEMO WEIGHTS` pill next to the score remain visible by
> default until verified `kaggle_historical_csv` weights (`is_synthetic: false`)
> are loaded.

## Refresh Exported Weights After Downloading Real Kaggle Data

Once official historical `train.csv` is placed in `../data/raw/train.csv`:

```sh
python3 ../src/export_weights.py
```

This overwrites `data/model_weights.json`, `data/cost_summary.json`, and
`data/fallback_bundle.js` with `data_source: "kaggle_historical_csv"` and
automatically clears the synthetic verification warning banner.
