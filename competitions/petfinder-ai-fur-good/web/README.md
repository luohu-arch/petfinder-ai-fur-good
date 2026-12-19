# Static Web Prototype: PetFinder.my - AI Fur Good

Ultra-low-cost, zero-server-inference static web prototype targeting both the
Main Track and the **$5,000 Budget Deployment Award** (~$1.50 / 1,000 MAU
including free-tier edge webhook & Turnstile anti-abuse assumption).

## Features

1. **Shelter Listing Urgency & Quality Optimizer**: Runs exported classical ML
   weights (`data/model_weights.json`, <50 KB) entirely client-side in JS
   (ASCII-normalized numerical parity with `src/model_pipeline.py` verified
   across ASCII, CJK, Malay, accented, and emoji listings). When trained on
   tabular-only historical `train.csv` (`image_features_trained: false`), photo
   sliders and the local `<canvas>` photo analyzer act strictly as an advisory
   shelter checklist without altering the ML probability.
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
