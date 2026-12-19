# PetFinder.my - AI Fur Good: Verified Rules & Compliance Checklist

> **Verification snapshot**: Distilled from Kaggle competition rules snapshot
> verified **2026-12-19 UTC**. Always re-check the live competition Rules tab
> before final submission in case of host updates.
>
> **Documentation license**: CC BY 4.0 (code in this repo: MIT).

## 1. Competition Overview & Key Dates

- **Competition URL**: `https://www.kaggle.com/competitions/petfinder-ai-fur-good`
- **Host**: PetFinder.my (Malaysia)
- **Format**: Hackathon (no Kaggle medals; judged deliverable package)
- **Launch Date**: 2026-12-15
- **Final Submission Deadline**: **2027-02-28 23:59 UTC**
- **Estimated Winner Announcement**: 2027-04-30

## 2. Prize Pool ($50,000 USD across 6 Cash Awards)

| Track / Award | Prize (USD) | Notes |
|---|---:|---|
| Main Track — 1st Place | $20,000 | Overall highest-scoring submission |
| Main Track — 2nd Place | $10,000 | Overall 2nd place |
| Main Track — 3rd Place | $5,000 | Overall 3rd place |
| **Budget Deployment Award** | **$5,000** | **Primary secondary target** (ultra-low cost + high margin) |
| Community Engagement Award | $5,000 | High-leverage shelter/donor community mechanics |
| Premium Feature Award | $5,000 | High-value optional donor/sponsor utility |
| **Total** | **$50,000** | **6 cash awards** |

## 3. Judging Rubric (100 Points, 0–4 Band Scoring Weighted)

| Criterion | Weight | What Judges Look For |
|---|---:|---|
| **Data Science & Modeling** | **30%** | Real ML model embedded in the product (pure non-ML web apps are ineligible), rigorous CV validation, clear baseline comparison, and honest error analysis |
| **Impact & Viability** | **30%** | Concrete money flow to shelters, credible donor/sponsor motivation to pay, and practical bot & abuse prevention |
| **Functionality & User Experience** | **20%** | Reliable handling of unseen inputs, smooth UX, sensible edge-case handling |
| **Operating Cost & Margin** | **10%** | Monthly hosting + inference cost per **1,000 MAU** vs expected fundraising; cheap classical models, cached outputs, and client/edge inference are explicitly favored over expensive live API chains |
| **Writeup & Demo Video** | **10%** | Clear statement of problem, method, cost model, validation, and limitations + <=3-minute demo video (clarity over flashy editing) |

## 4. Mandatory Deliverables Checklist

- [ ] **Kaggle Writeup**: <= **1,500 words** (covering problem, embedded ML validation/error analysis, money flow, simulated vs real hooks, anti-abuse, limitations, and 1,000-MAU cost table)
- [ ] **Public Kaggle Notebook**: runnable end-to-end without errors on official historical PetFinder.my data, clearly embedding the trained model & validation workflow
- [ ] **Live Testable Web Link + Public GitHub Repo**: accessible prototype handling new inputs cleanly (restricted/judge-only access link is permitted if needed to protect paid API quotas, though our static-cached architecture avoids runaway API billing)
- [ ] **Cover Image & Screenshots**: clear UI and model-output visuals
- [ ] **Demo Video**: <= **3 minutes** on YouTube demonstrating real unseen inputs, Notebook reproducibility, and cost-vs-margin table
- [ ] **1,000-MAU Monthly Cost Estimate**: transparent hosting + inference cost vs expected fundraising margin (`src/cost_model.py`)
- [ ] **Open-Source Licenses**: **MIT** (or Apache 2.0) for code; **CC BY 4.0** for Writeup & documentation

## 5. Hard Compliance Red Lines

- [ ] **ZERO live scraping or probing**: never crawl, scrape, packet-capture, or send automated requests to live `petfinder.my` pages or production APIs.
- [ ] **Permitted data only**: use official historical Kaggle PetFinder.my datasets and public external data compliant with Kaggle's **Reasonableness Standard**.
- [ ] **Pure digital fundraising only**: no physical merchandise, printing, inventory, warehousing, or shipping logistics.
- [ ] **Transparent simulation labeling**: explicitly mark any simulated payment gateways, donation ledgers, or sponsor-matching webhooks in both UI and Writeup.
- [ ] **Single account & no private code sharing**: one Kaggle account per participant; human owner completes login, Accept Rules, dataset download, and submission.
- [ ] **Reasonableness Standard for AI tools**: disclose AI coding/modeling tools honestly; avoid prohibitively expensive private data or exclusive APIs.

## 6. Public-Safety Secret & PII Pre-Publish Checklist

Before making any Notebook, GitHub repo, or live web demo public:

- [ ] Zero API keys, access tokens, webhooks, passwords, or `.env` files committed or hardcoded
- [ ] Zero `kaggle.json` or `.kaggle/` credentials in repo or notebook outputs
- [ ] Zero raw competition CSVs/images committed (`data/raw/` remains gitignored)
- [ ] Zero personal PII (real names, personal emails, street addresses, local home directory paths, school/employer names) in source, notebooks, screenshots, or demo data
- [ ] Zero synthetic-mode numbers mislabeled as real competition CV metrics

## 7. Eligibility, Payout & Tax Reference Notes (Mainland China & Hong Kong)

> Informational summary of public Kaggle rules only — not formal legal or tax advice.

- **Eligibility**: Official competition rules exclude only sanctioned regions (Crimea, DNR/LNR, Cuba, Iran, North Korea) and OFAC-sanctioned entities/individuals. Mainland China and Hong Kong residents are eligible to compete and claim prizes, subject to identity verification (`requiresIdentityVerification: true`) and strict one-account compliance.
- **Payout Channel**: Kaggle cash awards are disbursed via **Payoneer**. Winners must respond within 1 week of the official winner email and complete identity, tax-form, and OFAC compliance verification with exact name/document consistency.
- **Host Jurisdiction Note**: PetFinder.my is hosted in **Malaysia** (non-US host); applicable host-country tax compliance and withholding instructions are provided in the post-award notification package (unlike US-hosted competitions where IRS Form W-8BEN applies and Hong Kong has no US double-taxation treaty, which can trigger up to 30% US withholding).
- **FX & Tax Reporting**: Inbound Payoneer FX settlement into Mainland China personal bank accounts counts toward the annual USD $50,000 individual convenience FX quota and must be declared in accordance with local individual income tax law.
