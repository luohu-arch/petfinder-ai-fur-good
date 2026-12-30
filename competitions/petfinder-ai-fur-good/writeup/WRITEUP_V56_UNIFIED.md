# AI Fur Good v5.6: helping Malaysian shelters act on long-wait listings, offline

> Unified Kaggle Writeup (v5.2.2 model and metrics, v5.6 offline product). `writeup/WRITEUP_V521_DRAFT.md` is unchanged.
> Live app after the v5.6 publish: https://luohu-arch.github.io/petfinder-ai-fur-good/v56_portal/ (`/v52/` stays live
> for rollback). Code: `luohu-arch/petfinder-ai-fur-good`, commit `[[PENDING_V56_CODE_COMMIT]]`, model bundle
> `bf84f90a4bc8` unchanged since v5.1. Demo video (v5.2.2 baseline only): `[[PENDING_V521_VIDEO_URL]]`.
> MIT code, CC BY 4.0 text, academic entry.

## 1. Flag the top 20%, catch 42.3% of 100+ day waits

Long waits are common: 4,197 of 14,993 training listings (28%) were not adopted within 100 days. If a volunteer
works on the top 20% of listings by our batch estimate first, that group holds 42.3% of all 100+ day waits, a
2.117x lift over a random 20%. For each flagged listing the app offers next steps: fix the listing's biggest gaps,
make an urgent poster, or draft a campaign for the shelter to review, all on the volunteer's own device.

## 2. One listing, before and after

An illustrative composite, not a real outcome: a synthetic adult dog with one photo and a three-word description
opens in band R3 (61%). With three photos and a fuller, accurate description it drops to R2 (53%), and the app
drafts a watermarked spay/neuter campaign (RM250, [simulated]). The model counts photos and never sees pixels.

## 3. Models and validation

The primary target is `AdoptionSpeed >= 3`. The v5 teacher reaches AUC 0.7072 and the on-device students 0.7038
(batch) and 0.6954 (single listing), out-of-fold on 5 RescuerID-disjoint folds, CPU only. A second head covers
`AdoptionSpeed == 4` (100+ days or not adopted); CI95 from 1,000 rescuer-bootstrap resamples:

| `== 4` head (out-of-fold) | AUC | Top-20% lift | Brier | ECE |
|---|---:|---:|---:|---:|
| With shelter-volume features (batch) | **0.7748** [0.7571, 0.7934] | 2.117x | 0.1630 | 0.0176 |
| Listing alone (single listing) | **0.7573** [0.7443, 0.7696] | 2.050x | 0.1675 | 0.0182 |
| Leave-one-state-out, Selangor | 0.7740 / 0.7434 | 2.212x / 2.091x | 0.1535 / 0.1630 | 0.038 / 0.063 |

The batch AUC matches one public claim (0.773) within its interval but is not demonstrably better. Ranking
transfers to an unseen state; calibration shifts there, and we show it. Students are distilled from CPU
gradient-boosted teachers, so no server is needed. Leakage checks: 0/5,595 rescuer IDs and 0/14,993 pet IDs in the
bundle and fixtures, and 0 shared rescuers across every split.

## 4. Tried and held back

| Attempt | Pre-registered rule | Result |
|---|---|---|
| Track A nested calibration | Outer slope in [0.92, 1.08], ECE at most 0.010 | Slope 1.169, ECE 0.0161: held back |
| v5.3 GroupCV boost | Teacher and student each beat v5 on 4 of 5 folds | Student 2/5 (`HOLD_CV_GATE`) |
| v5.3.1 aligned teacher | Student beats v5 on 4 of 5 folds | 3/5 (`HOLD_V531_GATE`): 0 export bytes |

Nothing above shipped: both GroupCV attempts wrote 0 export bytes, and nine other calibrators also missed 0.010.
The bundle `bf84f90a4bc8` stays byte-identical to v5.1.

<!-- WRITEUP-V56-DELTA-BEGIN -->

## 5. The v5.6 offline shelter suite

v5.6 retrains nothing. It asks whether a small Malaysian shelter with one phone and weak internet can go from
"this listing needs help" to a saved poster quickly. Four static pages, no server, no accounts:

**Portal `/v56_portal/`.** A zero-JavaScript hub with a strict CSP that links the three tools below and states
every hold.

**Workflow `/v56/`.** Triage to poster in three required actions, in English, Bahasa Malaysia and Chinese, for a
360 px phone (44 px targets). First load is `42,704 B` (budget `65,536 B`); the full page is `302,448 B`.
The v5.1 model (`249,087 B` inner slice) loads only when asked. Shelters without reliable internet get
`petfinder-v56-offline.zip` (`103,183 B`, SHA-256 `42522554dc85`), which builds byte-identically twice and opens
from local files after a USB or Bluetooth copy.

**Share Studio `/v56_share_studio/`.** Edit a synthetic adoption or fundraising card and download it as SVG or
PNG in EN, BM or ZH, sized 1080x1080 for WhatsApp or 1080x1350 for Instagram, with a trilingual caption deck.
Fundraising goals are [simulated]; every card carries the triage disclaimer.

**Photo Enhancer `/v56_photo_enhancer/`.** A volunteer can brighten, rebalance colour and crop a pet photo
inside the browser tab: zero upload, no network, no storage. A seeded synthetic sample (default seed 7) lets a
judge try every control without a real photo. A readiness table scores exposure, contrast, sharpness and framing
before and after, from pixels only, with integer rounding and no randomness. The score is a pixel heuristic, not
a promise of adoption, and the model never sees it.

**Privacy and tests.** Every page has a strict CSP with no outside connections, no cookies, no storage and no
`innerHTML` or `eval`. Fail-closed verifiers pin each file by SHA-256 and check all page files against the 20,588
training identifiers: 0 matches. Each page and verifier went through independent blind review rounds before
being frozen.

**Not measured yet.** `NOT_YET_RUN`: a real 360 px Android phone. `UNMEASURED_PENDING_PILOT`: shelter outcomes.
`NEEDS_NATIVE_REVIEW`: BM and ZH copy. `MP4_HOLD_PENDING_KOKORO`: no narrated v5.6 video yet. `[simulated]`:
money figures and every listing.

<!-- WRITEUP-V56-DELTA-END -->

## 6. Campaigns, ledger and how we would measure impact

For R1-R3 listings, a pure function suggests a draft campaign tier from the listing's own fields (spay/neuter,
vaccination, food support, foster care). Amounts are labelled illustrative; the shelter sets the real amount from
a vet quote, and drafts are never published automatically. The impact ledger is append-only and hash-chained,
checked by eight rules (L1-L8): no payment or personal data, receipts verified by a named role, an "unfunded" line
when spending exceeds donations, and shelter-reported outcomes. **Pilot (pre-registered, not yet run):** a
consenting shelter switches the tool on in a stepped weekly rollout, so earlier weeks are the comparison; the
primary metric is days to adoption. Only weekly counts leave the shelter. We claim no partners: every entry is
synthetic.

## 7. Cost, speed and reproducibility

Single cost source: `web/data/cost_summary.json`, per 1,000 monthly active users for one month: GitHub Pages $0
(live today), a paid CDN $0.0847, and a conservative budget line of $1.50, which the margin below uses. Training
and inference use 0 GPU hours. The weights file is 249,087 bytes. In headless Chrome on one desktop, the
similar-text Worker hashed 15,000 synthetic listings in a median of 119.8 ms. The Kaggle CPU notebook
(`petfinder-v51-cpu-repro`, 0 GPU) rebuilds the bundle, enforcing AUCs within 5e-4, the bundle SHA-256, 0 rescuer
overlap and JavaScript/Python parity on 3,000 held-out rows.

## 8. Money flow and abuse controls

| Step | What happens | Status |
|---|---|---|
| Donor gives | The shelter's own existing payment page; money never passes through the app | Real |
| Sponsor match | A sponsor adds 15% on top of donations | [simulated] |
| 1,000 users, one month | $300 gross, $16.20 fees, $1.50 hosting: $282.30 net (94.1% margin) | [simulated] |
| Campaign abuse | Rules C1-C7: demo watermark, exact cost breakdown, disclaimer, no payment fields | Shipped |
| Duplicates | SimHash similar-text flag; QR and WhatsApp links carry text only | Shipped |

Every money figure is a [simulated] assumption from `cost_summary.json`; no donation has been processed.

## 9. Award map

| Award | Why eligible |
|---|---|
| Main | Honest validation (sections 1-4) and an offline product suite (section 5) |
| Budget Deployment | 0 GPU, $0 hosting today, 249 KB bundle, 94.1% [simulated] margin at the $1.50 line |
| Community Engagement | EN/BM/ZH pages, offline ZIP, share cards, shelter ledger, pilot plan |
| Premium Feature Award | Shipped sponsor poster; sponsor match [simulated], cost model only |

## 10. Limitations and holds

- **Selection optimism.** Variants were compared on the same folds, so AUCs may be slightly optimistic.
- **Calibration.** The `== 4` head's ECE (0.0176) is above our 0.010 goal and shifts on an unseen state.
- **Duplicate recall is modest.** Precision 0.975, but recall 0.55 for one typo and 0.24 for two word swaps.
- **Phones.** `NOT_YET_RUN`: layouts were checked offline, not on a real phone; timings come from one desktop.
- **Language.** `NEEDS_NATIVE_REVIEW`: Malay and Chinese strings await a native speaker.
- **Video.** `MP4_HOLD_PENDING_KOKORO`: the only demo video is the v5.2.2 baseline (offline Kokoro-82M voice,
  disclosed); no v5.6 video is claimed.
- **Evidence.** `UNMEASURED_PENDING_PILOT`: all examples are synthetic and no real shelter outcome exists yet.
- **Scope.** The app never handles money; outcomes would be self-reported by shelters.
