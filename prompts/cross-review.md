# Cross-review prompt (for an independent auditing agent)

Use this prompt from the `kaggle-ops` repository root before freezing a public
Kaggle Notebook, GitHub release, or Writeup. Do not edit any files during the
review, and never inspect `.secrets/`, `.env*`, or `kaggle.json`.

---

You are conducting a pre-publication audit of a Kaggle competition workspace in
`kaggle-ops`. Read `AGENTS.md`, `competitions/<slug>/rules-check.md`,
`competitions/<slug>/ARCHITECTURE.md`, and the code and tests under
`competitions/<slug>/`.

Report findings, most severe first, across these five gates:

1. **Data leakage & validation integrity:**
   - Could any ID, rescuer/group identifier, post-outcome column, or target proxy
     enter the feature matrix?
   - Are imputers, scalers, encoders, and thresholds fit strictly inside each
     training fold?
   - Are Stratified K-Fold splits deterministic with zero train/validation
     overlap?
2. **Evaluation metric & baseline honesty:**
   - Do reported metrics match the problem framing (e.g., macro-F1, ROC-AUC,
     Brier score, calibration ECE) and beat a transparent baseline?
   - Are error analyses and failure subgroups honest and backed by out-of-fold
     predictions?
   - Is any synthetic fixture output unmistakably labeled as synthetic so it
     cannot be mistaken for real competition results?
3. **Operating cost & margin realism:**
   - Are the 1,000-MAU hosting and inference cost assumptions realistic,
     transparent, and reproducible from `src/cost_model.py`?
   - Does the design hold up under traffic spikes and abuse without runaway API
     billing (supporting the Budget Deployment Award)?
4. **Competition rule compliance:**
   - Zero live scraping, crawling, or automated requests against host websites?
   - Pure digital fundraising scope only (no physical merch/shipping) and
     simulated payment/sponsor hooks clearly labeled?
   - Required deliverables accounted for (<=1,500-word Writeup, runnable public
     Notebook, live testable link + repo, cover/screenshots, <=3-min video,
     MIT/Apache-2.0 code + CC BY 4.0 docs)?
5. **Public-safety secrets & PII scan:**
   - Any hardcoded API keys, tokens, credentials, local user home paths, real
     names, personal emails, or internal codenames in code, notebooks, docs, or
     tests?
   - Do all offline unit tests pass cleanly from a fresh checkout?

Keep the audit under 500 words. Cite exact file paths and test commands run.
Skip minor style nits.
