# AI Fur Good v5.5: pre-registered shelter pilot protocol

- Ticket: PETFINDER-V55-SHELTER-OUTREACH (pure academic project).
- Pre-registered: 2026-12-28, before any shelter has been contacted.
- Shelters enrolled: 0. No partner, quote, outcome or donation exists, and none is implied anywhere in v5.5.
- Model: unchanged. The frozen v5.2.2 bundle (SHA-256 prefix bf84f90a4bc8) is not retrained or re-exported.
- Tooling: the offline page web/v55/ (poster studio, optional step timer, donor sensitivity table,
  reproducibility card) and the outreach kit docs/v55_outreach_kit.md.

## 1. Pre-registered metrics

Only M7 is measured, and only in the lab. Every field metric stays UNMEASURED_PENDING_PILOT until a consenting
shelter completes the baseline period below. No value is filled in before then.

| ID | Metric | Kind | Status | Value | Method |
|---|---|---|---|---|---|
| M7 | Offline flyer workflow step count | lab | MEASURED_LAB | 4 required actions (6 with the optional size and badge choices) | Deterministic count of the scripted steps in web/v55/app.js, checked against the page controls by tests/test_v55_bundle.py; no timing, no browser automation |
| M8 | Volunteer time per poster | field | UNMEASURED_PENDING_PILOT | - | Opt-in on-device timer; the volunteer copies the minutes into the weekly sheet by hand |
| M9 | Days to adoption for long-wait listings | field | UNMEASURED_PENDING_PILOT | - | Stepped rollout; the shelter's own earlier weeks are the comparison |
| M10 | Gifts the shelter links to posters | field | UNMEASURED_PENDING_PILOT | - | Shelter-side weekly count only; the app never handles money |
| M11 | Native-speaker copy acceptance | field | UNMEASURED_PENDING_PILOT | - | A volunteer reviewer marks each BM and ZH string ok or fix |

M7 is a lab proxy only. It says nothing about real volunteer time, which depends on skill, device and photo
quality.

## 2. Stepped rollout

1. Consent. The human project owner reads the shelter's own published contact policy, sends the one-page
   explainer from the outreach kit by hand, and waits for an explicit yes. No automated message is ever sent.
2. Baseline (4 weeks). The shelter works as usual and, if it agrees, fills in the weekly aggregate sheet.
3. Pilot (4 weeks). The shelter may use web/v55/ for long-wait listings. The sheet stays the same.
4. Review. Weekly counts from the baseline and pilot weeks are reported side by side, as counts.

The shelter may stop at any step. Skipping the baseline is allowed, but then no comparison is reported.

## 3. Data rules (aggregate only)

- Only five weekly numbers are ever shared: listings flagged, posters made, adoptions reported, minutes
  logged and gifts the shelter links to posters. All are optional.
- No adopter, donor, volunteer or pet-level record leaves the shelter. No photo leaves the device.
- The page stores nothing: no cookies, no browser storage, no network requests. The timer resets on reload.
- The shelter decides whether its name may ever be mentioned. The default is no.

## 4. Analysis plan

- Report the raw weekly counts and the median of each metric per phase, with the number of weeks.
- A minimum detectable effect is not stated in advance: it needs the shelter's own weekly variance, so it is
  computed only after the baseline and reported as such.
- The plausible effect on days to adoption includes zero and harm (volunteer time diverted from other work).
  The scenarios 0%, -5%, -15% and +5% are hypothetical scenarios, not claims.
- Small samples, seasonality and concurrent campaigns can dominate any difference; this is stated next to every
  reported number.

## 5. Stopping rules

The pilot stops at once, with no further data collected, if any of these happens:

- the shelter asks to stop, for any reason or none;
- any personal data appears in a shared sheet (the sheet is deleted and the shelter is told);
- volunteers report that the tool costs more time than it saves for two weeks in a row;
- any risk label is used to refuse or deprioritise care for an animal.

## 6. Withdrawal

The shelter can withdraw at any time without giving a reason. On withdrawal the project owner deletes every
copy of the shelter's sheet and confirms the deletion in writing. Withdrawal is never reported as a result.

## 7. Money

The page never handles money and never asks for payment details. The donor sensitivity table is derived
arithmetic from the frozen cost summary and every row is labelled [simulated]:

| Donors per 1,000 monthly users | Gross | Fees | Hosting | Net to shelters | Label |
|---:|---:|---:|---:|---:|---|
| 0 | $0.00 | $0.00 | $1.50 | -$1.50 | [simulated] |
| 1 | $12.00 | $0.65 | $1.50 | $9.85 | [simulated] |
| 5 | $60.00 | $3.24 | $1.50 | $55.26 | [simulated] |
| 25 | $300.00 | $16.20 | $1.50 | $282.30 | [simulated] |

Fees use the frozen rate in web/data/cost_summary.json (2.9% plus a fixed fee per gift); hosting is the
conservative per-1,000-user line; no sponsor match is assumed. The 25-donor row equals the Writeup figure.
