# Architecture: PetFinder.my - AI Fur Good

> **Dual Target**: Main Track ($20k / $10k / $5k) + **$5,000 Budget Deployment Award**
> **License**: Documentation CC BY 4.0 | Code MIT

## 1. Product Thesis

Rescue shelters on PetFinder.my face an asymmetric adoption bottleneck: pets
that remain unadopted past 30 days (`AdoptionSpeed` 3 or 4 in historical
PetFinder.my data) absorb disproportionate shelter food, boarding, and medical
costs, yet often suffer from fixable listing gaps (sparse descriptions, missing
medical-readiness details, or missing photos).

**AI Fur Good — Shelter Urgency & Digital Micro-Sponsorship Optimizer** embeds
a lightweight, interpretable classical ML model directly into an ultra-low-cost
pure-digital fundraising workflow:

1. **Predicts High-Urgency / Slow-Adoption Risk** from tabular attributes and
   ASCII-normalized text readability signals (plus optional image-quality
   features only when pre-extracted training image metrics exist).
2. **Generates an Actionable Listing Checklist** (deterministic linear
   attributions -> concrete shelter tips such as adding vaccination details,
   expanding brief bios, or uploading more photos; plus a local browser
   `<canvas>` photo analyzer whose quality metrics feed the photo-trained v2
   model, or act strictly as an advisory checklist when
   `image_features_trained: false`).
3. **Publishes a Pure-Digital Care-Goal Micro-Page** where donors fund digital
   care milestones (vaccination micro-grant, spay/neuter digital voucher,
   30-day senior shelter care pool) with transparent progress tracking and
   clearly labeled `[SIMULATED PAYMENT HOOK -- Demo Mode]` hooks.

Zero physical merchandise, zero warehousing, zero shipping, and zero live
scraping of `petfinder.my`.

## 2. System Topology (Decoupled Offline ML + Static Client-Side Web + Edge Guard)

```text
+-------------------------------------------------------------------+
|  OFFLINE ML PLANE (Free Kaggle Notebook / Local Batch Pipeline)   |
|                                                                   |
|  data/raw/train.csv (Official Historical PetFinder.my Dataset)    |
|          |                                                        |
|          v                                                        |
|  [1] BOM-Safe Schema Validator + Anti-Leakage Guard               |
|          |                                                        |
|          v                                                        |
|  [2] Dual Deterministic CV (fit scalers strictly per fold)        |
|      - Plain 5-Fold Stratified K-Fold                             |
|      - RescuerID-Grouped 5-Fold Stratified K-Fold (zero overlap)  |
|          |                                                        |
|          v                                                        |
|  [3] Lightweight Feature Engineering (Python <-> JS ASCII parity) |
|      - Tabular (15 features: age, species, medical, fee, photos)  |
|      - Text readability & CTA/medical cues (10 ASCII features)    |
|      - Optional image quality (4 features; auto-excluded when     |
|        absent in tabular-only train.csv so no OOD proxy forms)    |
|          |                                                        |
|          v                                                        |
|  [4] Regularized Classical Model + Baseline + Honest Error Audit  |
|          |                                                        |
|          v                                                        |
|  Compact Export (v4_student, ~157.9 KB):                          |
|                  web/data/model_weights.json                      |
|                + web/data/cost_summary.json                       |
+------------------------------+------------------------------------+
                               |
                      Static Build Artifact
                               |
                               v
+-------------------------------------------------------------------+
|  ONLINE PURE-DIGITAL WEB PROTOTYPE (Static CDN + Edge Guardrails) |
|                                                                   |
|  - Hosted on static CDN (Cloudflare Pages / GitHub Pages)         |
|  - Browser-side JS linear scoring using model_weights.json        |
|    => $0 per-request inference cost; immune to token-bill spikes  |
|  - Optional local browser <canvas> photo check (feeds the photo-  |
|    trained model; advisory-only if trained without photos)        |
|  - Shelter Listing Optimizer -> Urgency Score + Feature Bars      |
|  - Shareable Digital Care-Goal Micro-Page                         |
|    * Clearly labeled [SIMULATED PAYMENT HOOK -- Demo Mode]        |
|    * Transparent shelter payout breakdown (gateway fees on both   |
|      donor pledges and sponsor match; zero physical goods)        |
|  - Production Anti-Abuse & Payment Webhook Layer (Edge):          |
|    * Browser UI demonstrates the sliding-window rate limiter,     |
|      honeypot, duplicate fingerprint, and XSS sanitizer rules     |
|    * In production, this rule set runs on a free-tier edge worker |
|      (e.g., Cloudflare Workers + Turnstile per-IP protection)     |
|      alongside verified payment webhooks ($0 at 1k MAU, paid      |
|      plan budgeted above 5k MAU in src/cost_model.py)             |
+-------------------------------------------------------------------+
```

## 3. Why Classical + Static Client-Side Wins Both Main Track & Budget Award

| Rubric Dimension | Design Choice | Direct Impact |
|---|---|---|
| **Data Science & Modeling (30%)** | Leak-guarded Plain & `RescuerID`-Grouped Stratified K-Fold CV, Majority Prior baseline comparison, ROC-AUC + Macro-F1 + Brier + ECE + subgroup error analysis | Honest, reproducible modeling embedded directly in the user product |
| **Impact & Viability (30%)** | Pure-digital care milestones with shelter-directed allocation + edge-enforced sliding-window/Turnstile anti-abuse architecture | Clear value proposition for donors & sponsors without logistics overhead |
| **Functionality & UX (20%)** | Instant (<50 ms) client-side scoring verified for Python-vs-JS parity across ASCII/CJK/Malay/emoji inputs, strict CSP, fail-closed synthetic banner | Reliable interactive demo with zero cold-start latency |
| **Operating Cost & Margin (10%)** | Static CDN + compact v4_student JSON (~157.9 KB incl. 27,072 B int8 Micro-CNN, budget 250 KB) + free-tier edge webhook/guard (`src/cost_model.py`) | **$1.50/mo** at 1,000 MAU (**94.10%** donor-only margin; 85.5% cheaper than Low-Cost LLM, 98.5% cheaper than Premium LLM) |
| **Writeup & Demo Video (10%)** | Deterministic reports generated directly from `model_pipeline.py` and `cost_model.py` | Every number in the <=1,500-word Writeup and <=3-min video is reproducible |

## 4. Target Definition & Feature Groups

- **Target (`high_urgency`)**:
  - `1` when historical `AdoptionSpeed in {3, 4}` (adopted after 31–90 days or unadopted after 100 days).
  - `0` when historical `AdoptionSpeed in {0, 1, 2}` (adopted within 30 days).
- **Anti-Leakage Boundary**:
  - Identifiers (`PetID`, `Name`, `RescuerID`) and any target/outcome/post-adoption columns are blocked by `AntiLeakageGuard` before feature extraction. `RescuerID` is used exclusively as the CV group key in `stratified_group_kfold_indices`.
  - All feature means/standard deviations are fit exclusively inside each CV training fold.
  - Photo features (v2): `img_present` plus 9 quality metrics. Without real `train_images/` (`image_features_trained: false`) they are excluded from training and export, so browser photo meters cannot move the estimate. When photo-trained, a listing with Photo Count > 0 uses its uploaded metrics or, without an upload, the exported training `image_medians` (`img_present = 1`); with Photo Count 0 all photo features stay 0 and uploaded metrics are ignored, matching the training data, where every Photo Count 0 listing had no photo.

## 5. Anti-Abuse: Browser Rule Demo vs Production Edge Enforcement

Client-side JavaScript memory resets on page reload and is **not** server-side
security enforcement. Our design clearly separates the two layers:

1. **Hackathon Static Prototype (`web/app.js`)**: Demonstrates the exact
   **sliding-window** rate limiter, hidden honeypot trap, duplicate pledge
   fingerprint cooldown, high-amount anomaly flag, and HTML/script sanitization
   rules interactively so judges can stress-test abuse cases directly in the UI.
2. **Production Deployment (Edge Layer)**: Moves the same sliding-window
   counters, duplicate checks, Turnstile challenge verification, and signed
   payment webhook handlers onto a free-tier edge worker (e.g., Cloudflare
   Workers + KV/Durable Objects + Turnstile) so abusers cannot bypass checks
   via devtools or direct `POST` requests.
3. **Zero Unbounded Compute**: Because ML scoring executes strictly in the
   browser from static weights, bot floods cannot trigger paid inference bills.

## 6. Like-for-Like 1,000-MAU Unit Economics Summary

Synced directly with `python3 competitions/petfinder-ai-fur-good/src/cost_model.py`
(including an explicit **Edge Guard + Payment Webhook** line and charging
payment gateway fees on both donor pledges and sponsor-matched funds):

| Architecture | 1,000 MAU / mo | 10,000 MAU / mo | 50,000 MAU / mo | Donor-Only Net Margin (1k MAU) |
|---|---:|---:|---:|---:|
| **Static-Cached Classical ML (Target)** | **$1.50** | **$12.00** | **$40.00** | **94.10%** |
| Low-Cost Multimodal LLM API (Sensitivity) | $10.36 | $64.58 | $286.88 | 91.15% |
| Serverless Classical API (Mid-Tier) | $12.19 | $55.88 | $231.38 | 90.54% |
| Premium Multimodal LLM API Chain | $100.88 | $873.75 | $4,308.75 | 60.98% |

## 7. Four-Week Delivery Roadmap

- **Week 1 (Complete)**: Compliance guardrails, rules checklist, architecture, leak-guarded offline ML pipeline, cost-margin calculator, and unit tests.
- **Weeks 2–3 (Complete)**: Dual Stratified + `RescuerID`-Group CV, image-feature OOD exclusion, Unicode-verified Python-vs-JS parity, static web prototype, runnable `nbformat` v4 Kaggle Notebook, Writeup & demo video script drafts, and independent cross-review remediation.
- **Week 4 (Complete — Ready for Final Submission)**: Trained & exported real historical `train.csv` weights (`14,993` rows), populated verified CV & public deployment/notebook/video URLs in `docs/writeup_draft.md`, deployed `web/` to GitHub Pages, published the standalone public Kaggle Notebook and `2m46s` YouTube demo video, and verified clean secret/PII audits ahead of **2027-02-28 23:59 UTC**.

## v2 Upgrade: Multilingual NLP + Compact GBDT + Calibrated Blend

Full numbers: `docs/v2_cv_report.md`. Modules:

| Module | Role | Dependencies |
|---|---|---|
| `src/v2_features.py` | Tokenizer (ASCII/Latin words + char 4-grams, CJK uni/bigrams, emoji), EN/MS/ZH care cues, domain interactions, exported-artifact scoring, counterfactual tips | stdlib |
| `src/image_quality.py` | Photo-quality math on a downsampled RGB buffer (Pillow only for decoding) | stdlib (+ Pillow) |
| `src/v2_train.py` | Nested fold-safe CV ablation, final fit, compact export | numpy, scipy, scikit-learn |
| `web/fur_good_v2.js` | Line-for-line JS mirror of the two stdlib modules + Canvas downsampling | none |

- **Nested leakage control**: the TF-IDF vocabulary, IDF, top-K pruning and text model are fit per training fold; training-fold text logits come from an inner K-fold using the same scheme (RescuerID-grouped inside GroupCV). Inner K-fold cross-fitting picks the GBDT tree count (mean staged-loss curve), the blend weight and Platt calibration (kept only if it lowers inner log-loss). Zero RescuerID overlap is asserted on every outer and inner group split.
- **Export**: compact JSON (historical v2.1: 133,685 B; previous v3_cover: 137,596 B / ~137.6 KB; deployed v4_student: 157,912 B / ~157.9 KB with the 27,072 B int8 Micro-CNN student; budget 250 KB) holds the text vocabulary `[idf, coef]` (terms used by >= 25 distinct rescuers only, a privacy floor), the scaler and logistic weights, 189 depth-3 trees (`float32(x) <= threshold`, matching sklearn), the blend (logistic weight >= 0.25) and Platt parameters (identity unless inner CV improves), training-median photo metrics, and counterfactual templates. Inference costs $0 per request, so the static target stays at **$1.50 / 1,000 MAU**.
- **Parity**: tests assert Python-vs-JS `max_abs_diff < 1e-6` on text logits, tree sums, calibrated probabilities, counterfactual deltas, tokens/cues and image metrics (observed ~1e-16).
- **Photos**: `image_features_trained` is `true` only when real `train_images/` are loaded during training (the Kaggle notebook does this automatically). Historical v2.1 (public Kaggle Notebook Version 2, ~64 min, 133,685 B, GroupCV 0.6894) loaded 14,652 of 14,993 primary photos; the promoted `v3_cover` bundle (Kaggle GPU T4 x2 run, 137,596 B, PlainCV 0.7080 / GroupCV 0.6895) trains on the same 14,652 photo listings. With Photo Count >= 1 an uploaded photo re-scores the listing, and without an upload the training-median photo metrics are used; with Photo Count 0 uploads update only the meters. Uploading never edits Photo Count. With a bundle trained without photos, the meters are heuristic coaching and never change the probability.
- **Environments**: `python3 -m unittest discover -s competitions/petfinder-ai-fur-good/tests` runs the stdlib tests, including JS parity on the committed artifact; ML training tests are skipped there. `.venv/bin/python -m unittest ...` runs everything.

## v3 Upgrade: Multi-Photo Album, Gated Text Families, Optional Vision Distillation

Full numbers and the Kaggle T4 run guide: `docs/v3_cv_report.md`. Every v3 change is gated on paired, nested 5-fold `RescuerID`-grouped CV (ROC-AUC and Brier must hold; ECE may rise by at most 0.002).

| Module | Role | Dependencies |
|---|---|---|
| `src/image_quality.py` (v3 part) | `<PetID>-1..-5.jpg` extraction (cap 5) + compact album aggregates (max/mean sharpness, exposure mean/min, contrast, vibrancy, composite quality, cover-vs-best gap, aspect consistency); no photo-count feature (PhotoAmt carries it) | stdlib (+ Pillow) |
| `src/v3_features.py` | Album gate (`PhotoAmt <= 0` -> all zero), EN/MS/ZH readiness / style / language families, v2+v3 artifact scoring, Cover Photo Recommender, multilingual rewrite coach | stdlib |
| `src/vision_distill.py` | Frozen MobileNetV3-Small / EfficientNet-B0 from LOCAL weights only, mean+max pooled L2-normalized album embeddings, fold-local `StandardScaler -> PCA(24) -> LogisticRegression` teacher, fail-safe probe | numpy, scikit-learn (+ torch/torchvision or timm when enabled) |
| `src/v3_train.py` | Nested text-family gate, paired ablation (`v2_full`, `v3_text`, `v3_cover`, `v3_multiphoto`, `v3_vision_teacher`, `v3_distilled`), soft-label distillation, deployable-stage gate, export (< 250 KB) and report | numpy, scipy, scikit-learn |
| `web/fur_good_v3.js` | Line-for-line JS mirror of `v3_features.py` + album aggregation | none |

- **Real-data outcome (Kaggle GPU T4 x2, 46,503 real photos across 14,652 listings, 0 failed)**: the nested GroupCV gate rejected all three new text families (`text_families: []`); handcrafted `-1..-5.jpg` album aggregates (`0.7059 / 0.6894`) and naive browser student distillation (`0.7042 / 0.6854`) did not beat cover-only quality under GroupCV, so the gate promoted **`v3_cover`** (`137,596 B`, PlainCV `0.7080` / GroupCV `0.6895`, edging v2.1 `0.7074 / 0.6894`) into `web/data/`. Meanwhile the server-only frozen **MobileNetV3-Small** teacher reached PlainCV `0.7152` (`+0.0078` vs v2.1) / GroupCV `0.7001` (`+0.0107` vs v2.1), quantifying the visual-embedding ceiling for optional server/ONNX tiers while keeping v3 browser inference `$0` with zero neural weights (v4_student later added only the 27,072 B int8 Micro-CNN student, still `$0` in the browser).
- **v4 promotion (Kaggle GPU T4 x2, same 46,503 photos / 14,652 covers, 0 shared RescuerIDs)**: an int8 Micro-CNN student (27,072 B) distilled from the frozen MobileNetV3-Small teacher adds one cover-logit feature to the `v3_cover` stack. Paired GroupCV on the same folds and text logits: `v3_cover` ROC-AUC `0.6895` / Macro-F1 `0.6398` / Brier `0.2230` / ECE `0.0089` -> `v4_student` `0.6907` / `0.6449` / `0.2227` / `0.0063` (5-bin ECE; the 10-bin subgroup audit gives `0.0146`). The fail-closed gate decided `PROMOTE_V4_STUDENT` (10/10 checks), so `web/data/model_weights.json` is now the `v4_student` bundle (157,912 B, native vs exported max `|dp|` 7.201e-09); the previous `v3_cover` bundle is kept as `tests/fixtures/v3_cover_deployed_model_weights.json`. Reports: `docs/v4_cv_report.md`, `docs/v4_promotion_gate.json`, `docs/fairness_audit_v4.{json,md}` (flagged smaller cohorts: breed1 Domestic Long Hair, Siamese, Persian; states Perak, Negeri Sembilan, Melaka, Kedah, Pahang; five states with n < 50 suppressed).
- **v3 distillation (superseded by `v4_student`)**: training-fold `vision_teacher_logit` values are inner-CV out-of-fold; the student's soft targets `(1 - 0.5) * y + 0.5 * p_teacher` come from an inner-CV out-of-fold linear teacher; tree count, blend and Platt are selected on hard labels. No v3 browser bundle contains `vision_teacher_logit` or neural weights. The v4_student bundle adds only the 27,072 B int8 Micro-CNN student (`student_cnn`, run on the cover photo in the page); it never contains `vision_teacher_logit` or teacher weights.


## v5.3 incremental shelter tools (default OFF, CPU only, not in the v5.2 app)

`src/v53_shelter_ops.py` (stdlib only) with the CLI `scripts/v53_shelter_ops.py` and tests `tests/test_v53_shelter_ops.py`. Nothing under `web/` imports it, `build_v52_preview.py` never reads it, and every entry point refuses to run unless the caller opts in (`enabled=True`, or `--enable` on the CLI, which otherwise exits 3). The v5.2 app, its bundle `bf84f90a4bc8` and the Writeup are unchanged by it.

- **Weekly volunteer capacity tickets** (`plan`): input is a CSV or JSON with only `risk` (0 to 1), optional numeric `state` and optional `long_wait` (0/1, for checking on out-of-fold data); any other column, including IDs, names or free text, is refused. The team states how many listings it can act on per week; tickets go out in risk order (ties by row) and refer to listings only by their 1-based data-row number. Each cumulative worklist reports the model-implied share of long waits it covers and, with labels, the observed share with a deterministic row-bootstrap 95% interval. States passed as `--rank-only-state` get rank-only tickets with no probability (calibration shifts there), and per-state curves appear only for states with at least 500 rows. Pre-registered ship gate, not run here: on the sealed out-of-fold `== 4` predictions the top-20% capture must reproduce 42.3% within 0.1 pp.
- **Duplicate-listing recall candidates** (`dupes`, `bench`): text is normalised (NFKC, case-folded, punctuation folded, a fixed 14-pair Bahasa Melayu to English list), cut into character 4-grams, sketched with one-permutation MinHash (32 bins) and indexed with 8 LSH bands of 4 bins; candidates are confirmed by exact 4-gram Jaccard >= 0.70. Output is row-number pairs and scores only, never text. `bench` injects deterministic edited copies (1 typo, 3 typos, 2 pair-list swaps; seed 42) and reports recall per edit kind, precision with a Wilson lower bound, the stricter source-only precision, and flags on random distinct pairs. Ship gate: precision >= 0.975, Wilson LB >= 0.9658, 1-typo recall >= 0.80 and 0 flags on random distinct pairs. On synthetic fixtures the gate passes. A local run on the owner-supplied `train.csv` descriptions (2,000 copies, 14,993 rows, not committed) gave recall 0.9985 / 0.9745 / 1.000, precision 1.000 (LB 0.9991; source-only 0.5007, because the other matches are the source's own near-identical boilerplate siblings) and 0 of 200,000 random different-lister pairs flagged; without the different-lister rule 14 of 200,000 random pairs are flagged, all same-lister boilerplate. The web app keeps the v5.1 SimHash unchanged; this path would need its own browser port and the 15k-row < 200 ms Worker check before it could replace it.
- **Adoption fundraising card and photo preview** (`src/v53_adoption_card.py`, browser twin `src/web_v53/adoption_card_v53.js`, CLI `scripts/v53_adoption_card.py`): a client-side Canvas share card in English, Bahasa Melayu and Simplified Chinese for WhatsApp status / Instagram story (1080x1920), square (1080x1080) and portrait (1080x1350). It shows coarse listing facts, an optional letters-only nickname (any 9+ hex run is refused as a possible ID) and, for R1-R3, the v5.1 tier cost lines in integer sen. Every card carries a "simulated demo" watermark and states that amounts are illustrative and no payment is collected; it has no payment fields, links or phone numbers. Text is laid out with a fixed integer width model, so the Python and JS layouts are identical (`tests/fixtures/v53_card_parity.json`, 60 cards and 16 images, checked by `tests/test_web_v53.mjs`). The photo preview computes a 2%/98% stretch (gain <= 2.5x), a gamma toward mid-grey in [0.67, 1.5], one 256-entry lookup table, and a crop for the target aspect that puts the gradient-energy centroid on a third or the centre, plus a cost ledger (pixel operations, 0 GPU, 0 network, 0 uploads, $0). The browser module sits outside `web/`, so the Pages tree is unchanged.

## v5.2 launch coherence preflight and rollback

`scripts/v52_launch_preflight.py` (stdlib only, guards in `src/launch_guard_io.py`, tests `tests/test_v52_launch_preflight.py` and `tests/test_gate3_v52_launch_v53.py`) reads the four launch surfaces and fails closed if they disagree: Pages `/v52/` (9 files pinned at `fb9a08d6fccb`, VERSION 5.2, rollback banner in three languages, no stale "not deployed" wording, 28 offline files, bundle `bf84f90a4bc8`, 27 `/v51/` rollback pins), the Kaggle notebook (the Writeup, the video closing card and `docs/v52_launch_card.md` name the same single canonical `petfinder-v51-cpu-repro`; no v5.2 notebook or dataset is linked), `WRITEUP_V52.md` (byte-pinned at `97dedcfb770a`, line 5 "model bundle `bf84f90a4bc8` unchanged since v5.1", each placeholder once, header URLs equal the video closing-card URLs, the filled text passes the sha-pinned `check_writeup_v52.py --launched` rules) and the YouTube video (sealed Item 458 kit `0c757cf55a38`, MP4 `ecbeb7cb2e03`, all machine gates true). It also fails closed if the Writeup says "later commits docs only" (the superseded `e9031e4d5e4d` text) although non-documentation files (the v5.2 app, its tools and tests) changed after `11b49a27979a`. The pins form the successor set of the sealed launch-bundle kit (RC `98bddabe2d60` -> `fb9a08d6fccb`, MP4 `707a92c7775b` -> `ecbeb7cb2e03`, video kit -> `0c757cf55a38`, Writeup -> `97dedcfb770a`), recorded in `docs/v52_launch_card.md`, which the preflight checks against the code; `--code-commit` may not name live v5.1, the superseded RC or the pre-fix lineage (`fb9a08d6fccb`, `7c36f0e1dc9c`, `f77461eeaa53`). Exit 0 only with both human gates (H0 `--owner-audio-signoff ecbeb7cb2e03` and H1 a new `https://youtu.be/<11>` URL) and `--code-commit` naming the pushed launch HEAD; otherwise 3 (H0), 4 (H1) or 5 (both), and 1 for any machine-gate failure. The sealed Item 446 v5.2 dataset and notebook were built from the older RC `98bddabe2d60` and still carry the old "Preview build" banner; they are superseded by `stage`, which writes a deterministic stored zip (`a2fe02195812`, identical on Python 3.9, 3.12 and 3.13) of the pinned `web/v52` tree, the bundle, the Writeup and the v5.1 CPU notebook and re-checks the `/v51/` rollback banner with 0 stale and 0 visible preview wording (v5.3 stays default-off and is never staged). `rollback` checks that the `/v51/` target is byte-intact and prints the owner's rollback steps (R-1 reverts the whole `11b49a27979a..HEAD` range, never a force-push); nothing is pushed, deployed or uploaded by these tools. The Writeup and the launch card are compared in folded form (NFKC, `%XX` escapes decoded, zero-width and bidi characters removed, lower case): every Kaggle reference under any scheme, host, path, query, fragment or trailing slash must be the canonical notebook URL verbatim, the two unpublished v5.2 slugs are refused in any spelling, the card is byte-pinned, each superseded value (the successor-table values and the earlier zip `7e57a97d8253` and notebook `561f769fc565`) may appear only right after the word "superseded", and a v5.3 "default-on" statement fails the default-off check. A forbidden `--code-commit` (including a longer hash that shares a non-launch commit's 12-character prefix) fails at once with exit 1, even before H1, and output paths in directory syntax (a trailing separator) are refused.
