# AI Fur Good v5 — Zero-GPU, On-Device Adoption Help for Malaysian Shelters

> Demo video (1080p, offline TTS): https://youtu.be/d-c_Busf5Fs (Unlisted screen recording of the live build; narration is an offline text-to-speech voice)
> Live site: https://luohu-arch.github.io/petfinder-ai-fur-good/v5/ (v4.1 classic page at the site root for rollback)
> Kaggle notebook (CPU, 0 GPU): https://www.kaggle.com/code/kaee0088/petfinder-v5-cpu-repro
> Code: `luohu-arch/petfinder-ai-fur-good`, code commit `fa6d00c9670a26ca9ba25ce7e9392d3984df712b`; subsequent commit is docs-only · MIT code, CC BY 4.0 docs · academic entry

## 1. The problem

Shelters and independent rescuers in Malaysia post thousands of pets on PetFinder.my, usually from a phone, between feeding rounds, often in Bahasa Melayu or Chinese rather than English. A dark photo, a two-word description, or an "unsure" vaccination field quietly adds weeks to a pet's wait. Volunteers need a free tool that answers "what is slowing this pet down, and what can I fix in the next five minutes?" without an account, an upload, or a server bill.

AI Fur Good v5 is that tool: a static web app that scores a listing, explains what would help, fixes the photo, and produces ready-to-post posters, all inside the browser tab.

## 2. What changed in v5

v4.1 reached a GroupCV ROC-AUC of 0.6907 using photos and a GPU-trained micro-CNN. v5 beats it **with zero photos and zero GPU**, then makes the result usable in three languages on a basic phone.

| Model (5 RescuerID-disjoint folds, seed 42) | ROC-AUC |
|---|---:|
| `v2_full_rerun` (paired baseline, same folds and code) | 0.6849 |
| v4.1 live floor (photos + Micro-CNN, not paired) | 0.6907 |
| **`v5_teacher`** (HGB + logistic blend, with shelter context) | **0.7072** |
| **`v5_student`** (distilled edge GBDT, Batch CSV Triage) | **0.7038** |
| **`v5_student_listing_only`** (edge GBDT, Single Listing, shelter-free) | **0.6954** |

Paired against the v2 re-run, the teacher gains +0.0223 (rescuer-bootstrap CI95 [+0.0158, +0.0287]) and the batch student +0.0189 ([+0.0130, +0.0245]); every v5 row improves on 5/5 folds.

The target is `AdoptionSpeed >= 3` (waits more than a month). That is broader and harder than the `== 4` target some entries report, so AUCs are not directly comparable across entries.

## 3. How the model works (and why it is honest)

**Leak-proof validation.** Every number comes from the same StratifiedGroupKFold split grouped by RescuerID that v2–v4 used, so no shelter appears in both training and validation. Zero overlap is asserted in code on every outer and inner split. Every fitted object (target encodings, vocabularies, SVD, models, blend weights, Platt calibration) is fit on the outer training fold only; training rows of encoded columns come from inner grouped out-of-fold passes.

**Features that matter.**
- *In-fold smoothed priors* for breed, breed pair, state, colour, age × size, fee tier and care status, plus log-frequencies (count ≥ 2). This is the main lever: +0.0130 on its own.
- *Multilingual EN/BM/ZH cues*: script mix, Malay and English function-word ratios, medical, urgency, temperament and contact cues. Pet names are never read (`AntiLeakageGuard`).
- *Label-free shelter-volume aggregates* (portfolio size, photo habits, fee policy) for Batch CSV Triage, adding about +0.011. Single-Listing mode uses the shelter-free student, so a lone rescuer gets the same quality without uploading a portfolio.
- We report what did not help: TF-IDF SVD (−0.0020) and the extra multilingual block (−0.0002) are disclosed and kept out of the edge students.

**Distilled for the edge.** A 160-tree, depth-3 GBDT student learns the teacher's out-of-fold logits, with inner-OOF Platt calibration. OOF ECE is 0.0124 (0.0122 listing-only), but the inner-OOF Platt step is slightly overconfident: the outer calibration slope is 0.75 (0.7496, and 0.7350 listing-only). The risk bands are therefore a prioritization guide, not exact probabilities; nested calibration is the first planned post-launch fix. Both students and their shared tables ship as one JSON bundle: **202,500 B (197.8 KB)**, SHA-256 `6c277f7df1ca…`. A privacy scan finds 0/5,595 RescuerIDs and 0/14,993 PetIDs in it.

**Exact browser parity.** sklearn trees split on float32, so the browser compares `Math.fround(x) <= threshold`. Python's end-to-end check (raw record → exported tables → trees → logit) agrees with native sklearn to **1.49e-08** max |Δz| over 3,000 Fold 1 rows. Our Node test re-scores the same raw CSV rows in JavaScript, including CSV parsing, the tokenizer, priors, cues and per-shelter aggregates, and stays far inside the 1e-4 gate. CPython's Unicode tables are embedded so digit, uppercase and whitespace classes match exactly.

**Determinism.** OpenMP/BLAS are pinned to one thread. Artifacts are bit-identical across three thread settings, and re-exporting the bundle reproduces the same SHA-256.

## 4. The product: four tabs, three languages

The app is fully trilingual: **English, Bahasa Melayu and Simplified Chinese**. 253 keys × 3 locales pass a parity check and an automated *zero-English-leakage* audit (L13, `ok=true`). The language choice is remembered on the device.

1. **Single Listing.** A short form plus a free-text description in any language. The shelter-free student gives a "chance this pet waits more than a month" with a low, medium or high band. "What would help most" re-scores real edits (three more photos, a short video, vaccination, sterilisation, waiving the fee, a fuller description) and lists only changes that actually lower the risk. A 64-bit SimHash check flags copy-pasted descriptions that adopters tend to skip.
2. **Photo & Poster Studio.** A same-origin Web Worker enhances the photo with exposure stretch, gray-world white balance, CLAHE-lite and unsharp masking, plus a before/after slider and saliency smart crop (1:1, 4:5, 9:16). One tap renders **5 posters**: Instagram square and portrait, WhatsApp Status, WhatsApp card and TikTok, each validated against that app's UI safe zones with ≥ 4.5:1 text contrast. QR slots are non-scannable placeholders. Payment-like payloads are refused fail-closed.
3. **Shelter Impact & RM Tracker.** Campaign goals are stored in **integer sen** (never float ringgit) and validated against rules C1–C7: no payment or bank fields, mandatory disclaimers, breakdowns that sum to the goal, receipt placeholders, and honest verification badges. Pledges are simulated in memory only, and the demo data is labelled synthetic everywhere, including a watermark on sponsor posters.
4. **Batch CSV Triage & Benchmarks.** A shelter drops in its spreadsheet (PetFinder.my columns). The shelter-aware student ranks every row in milliseconds. RescuerID is used only in memory to group rows and is never stored, displayed or exported. The ranked download contains row numbers and scores only. The same tab shows the verified GroupCV table and a live in-browser speed test.

## 5. Cost, privacy and deployment

- **$0 server cost per listing or photo.** All inference, image processing and poster rendering run in the browser. On GitHub Pages the hosting cost is **$0**. On a paid static CDN with no browser caching, 1,000 monthly users × 4 visits costs **$0.0689 per 1,000 MAU** (0.81 GB egress at $0.085/GB).
- **Zero network calls** besides the same-origin model file. A strict CSP (`default-src 'self'`) blocks external scripts, fonts, trackers and CDNs, and the page uses system font stacks.
- **Photos never leave the phone.** Re-encoding through the canvas strips EXIF and GPS.
- **Rollback-safe.** The frozen v4.1 weights stay byte-identical (`model_weights.json` and `model_weights_v4_1.json`, SHA-256 `3776db3b2430…`), and the v4.1 page is untouched. Rolling back means pointing links back to the root page.

## 6. Reproducibility

- `notebooks/petfinder_v5_cpu_repro.ipynb` runs the full GroupCV ablation and the dual-student export on CPU, with zero GPU and zero network. On the pinned Python 3.9.6 / numpy 2.0.2 / scipy 1.13.1 / scikit-learn 1.6.1 runtime it enforces AUCs within 5e-4 and the byte-exact bundle SHA `6c277f7df1ca` (`FURGOOD_STRICT_SHA=1`). Other runtimes use a 0.0025 AUC tolerance and print a `RUNTIME_DRIFT_NOTE` for the bundle.
- Public Kaggle run (Version 3): 1347.6s total (CV 960s, final students 334.3s), 0.00 h GPU (Accelerator = None, Internet = Off), Python 3.13.18 / numpy 2.1.3 / scipy 1.16.3 / scikit-learn 1.6.1 / threadpoolctl 3.7.0. AUCs vs reference: `v2_full_rerun` 0.6858 (+0.0009), `v5_teacher` 0.7064 (−0.0008; +0.0206 [0.0137, 0.0275] 5/5), `v5_student` 0.7026 (−0.0012; +0.0168 [0.0108, 0.0226] 5/5), `v5_student_listing_only` 0.6956 (+0.0002; +0.0098 [0.0042, 0.0152] 5/5). Fold 1 parity max|Δz| 1.497e-08 / 1.599e-08, final 1.503e-08 / 1.448e-08 (0 > 1e-4); overlap 0/0; privacy 0/5,595 RescuerID, 0/14,993 PetID; $0.069 / 1,000 MAU CDN, $0 Pages. Its bundle (202,881 B, `19c596ff5739`) carries a `RUNTIME_DRIFT_NOTE`; the shipped bundle is the pinned build.
- `scripts/export_v5_web_bundle.py` regenerates `web/data/model_weights_v5.json` byte for byte and writes the Fold 1 parity reference.
- `tests/test_web_v5.mjs` (Node, zero dependencies) covers JS-vs-Python parity on real Fold 1 rows, L13 leakage, Canvas, posters, RM, SimHash, link integrity and zero external URLs; `tests/test_v5.py` covers the modeling pipeline.
- `scripts/capture_v5_demo_clips.mjs` records the eight narrated demo shots from the local build (loopback only).

## 7. Limitations and next steps

- v4.1 vs v5 is not strictly paired, because v4.1 needs photos.
- Seven v5 variants were compared on the same folds, so mild selection optimism is possible. Every row still beats the baseline on 5/5 folds.
- The score estimates "waits more than a month" from historical listings. It is a guide, not a promise, and the UI says so.
- Campaigns are a demo schema. A real pilot would need a partner shelter, verified documents and the shelter's own official donation channel.
