# Static Web Prototype: PetFinder.my - AI Fur Good

Ultra-low-cost, zero-server-inference static web prototype targeting both the
Main Track and the **$5,000 Budget Deployment Award** (~$1.50 / 1,000 MAU).

## Features

1. **Shelter Listing Urgency & Quality Optimizer**: Runs exported classical ML
   weights (`data/model_weights.json`, <50 KB) entirely client-side in JS
   (exact numerical parity with `src/model_pipeline.py`), plus optional local
   browser `<canvas>` photo brightness/sharpness analysis.
2. **Pure-Digital Care Micro-Sponsorship Card**: Explicitly labeled
   `[SIMULATED PAYMENT HOOK -- Demo Mode]`, zero physical merchandise or
   shipping, with transparent cost-to-shelter allocation math.
3. **Built-In Anti-Abuse & Bot Protection**: Sliding-window rate limiter,
   hidden honeypot trap, duplicate pledge fingerprint check, high-amount
   anomaly flag, and HTML/script sanitization with judge test buttons.
4. **Embedded 1,000-MAU Cost & Margin Dashboard**: Renders
   `data/cost_summary.json` comparing Static-Cached Classical ML vs Serverless
   Classical API vs Live Multimodal LLM API chains.

## Run Locally

From the `competitions/petfinder-ai-fur-good/web` directory:

```sh
python3 -m http.server 8080
```

Then open `http://localhost:8080` in your browser.

> **Direct `file://` fallback**: If opened directly as `file://.../index.html`
> (where browsers block `fetch()`), the page automatically falls back to
> `data/fallback_bundle.js` (generated from the exact same exported JSON) and
> displays an informational banner.

## Refresh Exported Weights After Downloading Real Kaggle Data

Once official historical `train.csv` is placed in `../data/raw/train.csv`:

```sh
python3 ../src/export_weights.py
```

This overwrites `data/model_weights.json`, `data/cost_summary.json`, and
`data/fallback_bundle.js` with `data_source: "kaggle_historical_csv"` and
automatically removes the synthetic verification warning banner.

## Free Static Deployment Options

Deploy the `web/` folder directly (zero build step, zero backend secrets):
- Cloudflare Pages
- GitHub Pages
- Netlify Drop / Static Deploy
