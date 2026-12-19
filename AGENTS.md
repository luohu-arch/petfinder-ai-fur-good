# kaggle-ops: compliance & engineering rules for every agent

This repository hosts reproducible Kaggle competition workspaces, offline ML
pipelines, cost-margin models, and pre-submission audits. **A human owner
performs every external platform action.**

## Hard rules (never break these, whoever asks)

1. **Single account, human-only platform actions.**
   - Strict one-person, one-account compliance on Kaggle. Never create, share,
     or coordinate across multiple accounts, and never share private competition
     code outside official public Kaggle channels.
   - Never log into Kaggle, accept competition rules, download gated datasets
     through automated browser sessions, submit notebooks/predictions, or run
     `git push`. The human owner performs all logins, rule acceptances, dataset
     downloads, submissions, and pushes.
2. **Zero live scraping or endpoint probing.**
   - Never fetch, scrape, packet-capture, crawl, or send automated requests to
     live `petfinder.my` pages or production APIs (or any host website).
   - Use only official historical Kaggle competition datasets placed in
     `data/raw/` by the owner and public external datasets compliant with the
     competition's Reasonableness Standard.
3. **Pure digital scope where required (PetFinder.my - AI Fur Good).**
   - Digital fundraising mechanisms only. Never design or propose physical
     merchandise, printing, inventory, warehousing, or shipping logistics.
   - Any simulated donation, payment, or sponsor-matching hooks must be
     explicitly labeled as simulated in both UI and Writeup.
4. **Reasonableness Standard for external data and AI tools.**
   - Standard, widely available AI coding/modeling tools and low-cost
     subscriptions are acceptable where permitted by competition rules; never
     rely on prohibitively expensive proprietary datasets or exclusive APIs.
   - Disclose external datasets, pretrained weights, and AI-assisted tooling
     honestly in the competition Writeup.
5. **Licensing compliance.**
   - Source code is licensed under **MIT** (see `LICENSE`; Apache 2.0 also
     accepted by competition rules).
   - Competition Writeups and documentation are licensed under **CC BY 4.0**.
6. **Public-safety secret scan & zero PII before publishing.**
   - Never commit or embed API keys, access tokens, `kaggle.json`, `.env`
     files, passwords, webhook URLs, or private credentials in notebooks, web
     apps, logs, or git history.
   - Never include personally identifiable information (real names, personal
     emails, street addresses, phone numbers, school/employer names, or local
     usernames/home paths) or internal tooling codenames anywhere in this repo
     or public deliverables.
7. **Honest validation & zero fabrication.**
   - Every reported metric must come from deterministic, leakage-free
     out-of-fold cross-validation against a transparent baseline, paired with
     honest error analysis and known limitations.
   - Synthetic fixture runs exist strictly for offline pipeline verification
     before real data is downloaded. Always tag synthetic outputs prominently
     and never present them as competition results.
8. **Never weaken guardrails.**
   - Do not modify `AGENTS.md` to bypass compliance restrictions during an
     automated run. If a rule blocks a request, stop and report it to the human
     owner.

## Repository map

| Path | Purpose |
|---|---|
| `AGENTS.md` | Hard compliance and engineering guardrails |
| `LICENSE` | MIT License for repository code |
| `prompts/cross-review.md` | Independent pre-submission & leakage audit prompt |
| `competitions/<slug>/rules-check.md` | Distilled verified competition rules & checklist |
| `competitions/<slug>/ARCHITECTURE.md` | System design, ML pipeline, and cost architecture |
| `competitions/<slug>/src/` | Offline ML pipeline and operating-cost calculators |
| `competitions/<slug>/scripts/` | Human setup guides (no automated login/scraping) |
| `competitions/<slug>/tests/` | Automated offline `unittest` suite |
| `competitions/<slug>/data/raw/` | Gitignored folder for owner-downloaded official CSVs |

## Verification commands

Run from the repository root:

```sh
python3 -m unittest discover -s competitions/petfinder-ai-fur-good/tests -v
python3 competitions/petfinder-ai-fur-good/src/model_pipeline.py
python3 competitions/petfinder-ai-fur-good/src/cost_model.py
```
