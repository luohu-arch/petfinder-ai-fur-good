# PetFinder.my - AI Fur Good: Shelter Listing Optimizer & Pure-Digital Micro-Sponsorship

> **License**: Writeup & documentation under **CC BY 4.0**; source code under **MIT**.
> **Compliance**: Official historical Kaggle PetFinder.my datasets only. Zero live scraping or automated requests to `petfinder.my`. Pure digital fundraising only (zero physical merchandise, printing, or shipping). All payment and sponsor-match hooks are labeled `[SIMULATED PAYMENT HOOK -- Demo Mode]`.

---

## 1. Problem & Pure-Digital Product Thesis

Photogenic young pets are adopted within days, while older animals and sparse listings often wait past 30 days (`AdoptionSpeed` 3–4), draining shelter food, boarding and vet budgets.

**AI Fur Good** embeds a leak-guarded, calibrated ML ensemble inside an ultra-low-cost static web app:

1. **Shelter Listing Optimizer**: scores listings in-browser (`137.6 KB` JSON, `$0` server inference), re-scores live on every edit, ranks fixes by real counterfactual deltas, coaches EN/MS/ZH rewrites, and checks 1–5 local photos on a Canvas (never uploaded) to recommend the best cover.
2. **Pure-Digital Micro-Sponsorship**: turns high-urgency listings into shareable digital care milestones with transparent allocation and zero physical logistics.

---

## 2. Data Science & Modeling (30%)

### Framing & Anti-Leakage
- **Target**: `high_urgency = 1` when `AdoptionSpeed >= 3`.
- **Leakage guard**: BOM-safe schema validation; `PetID`, `Name`, `RescuerID`, `AdoptionSpeed` and `post_*`/`target_*`/`outcome_*` columns are stripped before feature extraction.
- **Nested fold-safe CV**: every scaler, TF-IDF vocabulary, text model, GBDT, tree count, blend weight, Platt calibrator, text-family gate and vision teacher head is fit strictly inside each outer training fold (inner K-fold OOF logits). We report paired **Plain Stratified 5-fold** and **`RescuerID`-Grouped Stratified 5-fold** CV (5,595 rescuers; zero shared rescuers asserted on every outer and inner split).

### Deployed `v3_cover` Model (all client-side)
1. **Tabular + interactions**: v1's 25 features plus age bucket × species, purebred flag, fee tiers, photo saturation, health-completeness fractions and description-length × photo ratios.
2. **Multilingual NLP**: deterministic tokenizer (Latin words + char 4-grams, CJK uni/bigrams, emoji) into a TF-IDF logistic model (top 2,500 terms; ≥25 distinct rescuers per term privacy floor) plus EN/MS/ZH care cues.
3. **Compact ensemble**: 189 depth-3 trees (median GroupCV inner choice) blended with standardized logistic (`w_linear = 0.25`; inner CV rejected Platt). Export: `137,596 B` (`137.6 KB`, budget `250 KB`); native-vs-export max `|Δp| = 7.79e-09`.
4. **Cover photo quality**: each listing's first valid photo (EXIF-aware, area-averaged to 64 px) yields resolution, exposure, contrast, sharpness, edge and colour metrics; Photo Count ≥ 1 without an upload uses training medians, while Photo Count 0 zeroes all photo features.

### Paired Ablation (14,993 rows; 46,503 real photos, 0 failed; Kaggle T4 x2, 7,238 s, seed 42)

| Stage | Plain AUC | Plain Macro-F1 | Plain Brier | Plain ECE | Group AUC | Group Macro-F1 | Group Brier | Group ECE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v2.1 ref (Kaggle V2, `-1.jpg`, 133.7 KB) | 0.7074 | 0.6490 | 0.2175 | 0.0034 | 0.6894 | 0.6382 | 0.2231 | 0.0088 |
| v1 baseline (tabular+readability logistic) | 0.6465 | 0.6077 | 0.2341 | 0.0085 | 0.6439 | 0.6051 | 0.2348 | 0.0089 |
| v2 CSV-only (`full`, paired re-run) | 0.7045 | 0.6459 | 0.2183 | 0.0048 | 0.6855 | 0.6342 | 0.2241 | 0.0075 |
| + gated v3 text families (nested GroupCV) | 0.7059 | 0.6477 | 0.2179 | 0.0057 | 0.6855 | 0.6342 | 0.2241 | 0.0075 |
| **+ cover photo (`v3_cover`, promoted)** | **0.7080** | **0.6509** | **0.2173** | **0.0040** | **0.6895** | **0.6398** | **0.2230** | **0.0089** |
| + multi-photo album (`-1..-5.jpg`, edge) | 0.7059 | 0.6493 | 0.2179 | 0.0038 | 0.6894 | 0.6392 | 0.2230 | 0.0087 |
| + OOF MobileNetV3-Small teacher (server ref) | 0.7152 | 0.6614 | 0.2150 | 0.0029 | 0.7001 | 0.6439 | 0.2198 | 0.0093 |
| multi-photo distilled student (edge) | 0.7042 | 0.6525 | 0.2184 | 0.0052 | 0.6854 | 0.6373 | 0.2241 | 0.0042 |

Majority-prior AUC is `0.4999`. **Honest v3 gate outcome** (GroupCV rule: hold AUC & Brier, ECE rise ≤ `0.002`):
- **Nested text-family gate**: rejected all 3 new EN/MS/ZH families (`readiness`, `style`, `lang` → `text_families: []`); inner GroupCV AUC fell `0.0010–0.0015` and Brier rose.
- **Multi-photo & distillation vs cover**: handcrafted `-1..-5.jpg` aggregates (`0.7059 / 0.6894`) and naive soft-label browser student distillation (`0.7042 / 0.6854`) did **not** beat cover-only quality under GroupCV, so **`v3_cover`** (`0.7080 / 0.6895`, edging v2.1 `0.7074 / 0.6894`, `+0.0456` GroupCV AUC over v1) is promoted.
- **Visual-embedding ceiling**: the server-only frozen **MobileNetV3-Small** CUDA teacher (46,503 photos across 14,652 listings, 0 failed; mean+max L2-pooled embeddings → fold-local Scaler→PCA→logistic) reached **PlainCV `0.7152` (`+0.0078` vs v2.1) / GroupCV `0.7001` (`+0.0107` vs v2.1)**, quantifying the ceiling for optional server/ONNX tiers while keeping browser inference `$0` with zero neural weights.

### Honest Error Analysis & Limitations
- **Rescuer generalization**: Plain→Group AUC drops `0.0185` for `v3_cover` vs `0.0026` for v1, driven by rescuer-reused templates (`0.6849 → 0.6700` at the text stage). GroupCV (`0.6895`, `+0.0456` over v1) is the metric we stand behind.
- **Subgroups & calibration**: on GroupCV, `speed_4` (n=4,197) error drops from v1 (`0.3531` → `0.2664` on v2.1 / `0.2726` on `v3_distilled`), `speed_3` (n=3,259) remains hardest (`0.5361` → `0.5167–0.5253`), and `no_photo` listings (n=341, observed slow rate `0.7243`) remain noisy. `v3_cover` GroupCV ECE is `0.0089` (pooled slope `1.0677`, slightly under-confident on unseen rescuers).
- **Limits**: listings miss local demand and foster networks; scores guide listing edits and fundraising triage, never animal decisions.

---

## 3. Impact, Viability & Anti-Abuse (30%)

- **Money Flow to Shelters**: supporters fund digital care milestones (`$12` vaccination micro-grant, `$25` sterilization voucher, `$40` senior care pool); verified local rails route funds minus gateway fees. Demo payment and `+15%` match hooks are badged `[SIMULATED PAYMENT HOOK -- Demo Mode]`.
- **Donor & Sponsor Motivation**: transparent per-dollar allocation plus a shareable digital care card; sponsors verify matching impact.
- **Bot & Abuse Prevention (Demo vs Production)**:
  1. *Zero Unbounded Inference Cost*: client-side scoring prevents token-exhaustion attacks.
  2. *Edge-Designed Rule Set*: browser demos the **sliding-window** rate limiter, honeypot, duplicate-pledge check, high-amount flag (`>=$250`) and HTML sanitizer; production runs on a free-tier edge worker (Cloudflare Workers + Turnstile, budgeted in Section 5) with signed webhooks.

---

## 4. Functionality & User Experience (20%)

- **Live, explainable editing**: every edit re-scores instantly; ranked tips show real counterfactual risk deltas.
- **Multilingual coach**: EN/MS/ZH rewrite lines (care status strictly from fields marked Yes, adoption steps, specifics prompts) with exact model deltas and an append button.
- **Cover Photo Recommender**: 1–5 local photos render Canvas meters; each re-scores as Photo #1 (Photo Count ≥ 1) to rank cover lift. Nothing is uploaded.
- **Verified parity**: native-vs-export max `|Δp| = 7.79e-09`; Python-vs-JS max diff `<= 1e-12` across ASCII, CJK, Malay, emoji, Photo Count 0, single- and multi-photo inputs.
- **Defense in depth**: strict CSP (no `unsafe-inline`), fail-closed synthetic banner, input clamping, `file://` fallback and in-app model card.

---

## 5. Operating Cost & Margin (10% — Budget Deployment Award Target)

Generated reproducibly by `src/cost_model.py` (`web/data/cost_summary.json`) at **1,000 MAU** (7,500 inferences/mo, simulated 2.5% conversion, `$12` avg pledge, `2.9% + $0.30` gateway fees on both donor and sponsor-match rails), including **Edge Guard + Payment Webhook** (`$0` at 1k MAU under free-tier Cloudflare Workers + Turnstile; `$5+/mo` above 5k MAU):

| Architecture | Hosting | Edge + Webhook | Inference | Total Infra | Donor-Only Margin (0% Match) | With-Match Margin (+15%) | Break-Even Donors |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Static-Cached Classical ML (Target)** | $1.50 | $0.00 | $0.00 | **$1.50** | **$282.30 (94.10%)** | **$325.69 (94.40%)** | **1** |
| Serverless Classical API | $12.00 | $0.00 | $0.19 | $12.19 | $271.61 (90.54%) | $315.01 (91.31%) | 2 |
| Low-Cost Multimodal LLM API (Sensitivity) | $6.00 | $0.00 | $4.36 | $10.36 | $273.44 (91.15%) | $316.84 (91.84%) | 1 |
| Premium Multimodal LLM Chain | $12.00 | $6.00 | $82.88 | $100.88 | $182.93 (60.98%) | $226.32 (65.60%) | 9 |

- **Budget Advantage**: **85.52%** cheaper than Low-Cost LLM and **98.51%** cheaper than Premium LLM at 1,000 MAU; at 50,000 MAU, **$40.00/mo** vs **$286.88/mo** and **$4,308.75/mo**.

---

## 6. Writeup & Demo Video (10%)

- **Live Testable Prototype**: https://luohu-arch.github.io/petfinder-ai-fur-good/
- **Public GitHub Repository (MIT)**: https://github.com/luohu-arch/petfinder-ai-fur-good
- **Public Kaggle Notebook**: https://www.kaggle.com/code/kaee0088/petfinder-my-ai-fur-good-classical-ml-dual-cv
- **Demo Video (<= 3 minutes)**: https://youtu.be/JlrDgPLC3Mo
- **Disclosure & Licensing**: Standard AI coding assistants were used for scaffolding, tests and auditing under Kaggle's Reasonableness Standard; training runs reproducibly on free Kaggle resources (T4 vision ablation uses local publicly licensed `torchvision` MobileNetV3-Small weights attached with Internet off). Code: **MIT**; Writeup & docs: **CC BY 4.0**.
