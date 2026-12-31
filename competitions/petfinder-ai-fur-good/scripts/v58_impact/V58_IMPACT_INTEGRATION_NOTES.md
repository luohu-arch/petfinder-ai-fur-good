# V58 Impact Integration Notes (Item 847, W-PF58-IMPACT)

Status: `UNVERIFIED_OFFLINE`. Everything in this pack runs on synthetic cohorts and synthetic profiles only. No real
PetFinder train/test rows were read for modeling or rendering, no GPU was used, and no network was touched.

## Scope and frozen state

- Live `v5.7` stays untouched: `kaggle-ops` `main` HEAD `9e62176d74bf` (LIVE_GO), 0 writes from this item.
- Frozen packs untouched: `PACK823` `SHA256SUMS` `6ed8c73c81b8`, `PACK837` `SHA256SUMS` `3f909f734b04`.
- Both `C-DEM-1` holds are preserved as-is: `MP4_HOLD_PENDING_KOKORO` and `HOLD_KOKORO_WEIGHTS_MISSING`. This pack
  does not render video or audio and does not touch the Kokoro path.
- Target: a future `v5.8` Pages route plus a Writeup addendum before the `2027-02-28` judging deadline.

## Pack contents

| file | role |
|---|---|
| `trilingual_shelter_poster_gen.py` | en / bm / zh SVG + single-file HTML adoption and fundraising cards |
| `shelter_triage_uncertainty_calibrator.py` | GroupCV split-conformal intervals and urgency-tier calibration |
| `test_pf58_impact.py` | stdlib unittest suite (posters, escaping, offline assets, conformal checks, rc=2) |
| `V58_IMPACT_INTEGRATION_NOTES.md` | this blueprint |

All four are pure Python 3.9+ stdlib or ASCII markdown and are covered by the sorted `SHA256SUMS`.

## Poster generator

- Formats: WhatsApp square `1080x1080`, Instagram portrait `1080x1350`, Xiaohongshu portrait `1242x1660`.
- Languages: English (`en`), Bahasa Melayu (`bm`, HTML `lang="ms"`), Simplified Chinese (`zh`, `lang="zh-Hans"`).
  The source stays pure ASCII; BM/ZH strings use Python `\uXXXX` escapes and are emitted as UTF-8.
- Input profile fields (all required, unknown fields refused): `id` (must match `SYN-XX-NNNN`), `name`, `species`
  (`dog`/`cat`), `age_band` (`baby`/`young`/`adult`/`senior`), `urgency` (`CRITICAL`/`HIGH`/`STANDARD`),
  `days_lo`, `days_hi` (calibrated interval, `0 <= lo <= hi <= 365`), `coverage` (`80` or `90`), `vaccinated`,
  `neutered` (booleans), `zone` (free text), `mode` (`adoption`/`fundraising`).
- Safety: every text node and attribute is escaped for `&`, `<`, `>`, `"`, `'`; free text with URLs, e-mail markers,
  phone-like digit runs or control characters is refused with exit code 2. The only `http` string in any output is
  the mandatory SVG namespace. HTML carries a `default-src 'none'` CSP, generic `sans-serif` fonts, no images, no
  scripts, no links. The QR box is a hash-derived placeholder pattern and encodes nothing.
- Text that is estimated to overflow is shrunk by font size (never stretched); 64-char zones stay inside the card.
- Usage: `python3 -I -B trilingual_shelter_poster_gen.py --demo --out-dir OUT [--formats a,b] [--langs a,b]`
  or `--batch-json FILE`. It writes `<id>_<lang>_<format>.svg|.html` plus `manifest.json` (sizes, sha256).

## Triage calibrator

- Synthetic cohort: 8 shelters x 60 pets (seed 847), per-shelter intercept shift and heteroscedastic noise, features
  age, species, vaccination, neuter, photo quality, log description words, fee flag. Target: synthetic days to
  adoption.
- GroupCV: 4 shelter-disjoint folds; per fold, train / calibration / test shelter sets are pairwise disjoint.
  Ridge baseline (lambda 1.0) plus a ridge difficulty model for locally adaptive (`norm`) intervals.
- Quantile rule: the `ceil((n + 1)(1 - alpha))`-th smallest calibration score; alpha limited to `[0.05, 0.50]`.
- Urgency queue: CRITICAL 10 %, HIGH 20 %, STANDARD 70 %; point ranking vs conformal-upper-bound ranking, scored
  against the synthetic top-30 % long-stay set.
- Usage: `python3 -I -B shelter_triage_uncertainty_calibrator.py --demo-cohort --seed 847 --alpha 0.10,0.20
  --format json|md`.

Honest reading of the demo numbers: conformal intervals reach near-nominal pooled coverage while the uncalibrated
in-sample residual quantile undercovers; worst-shelter coverage stays well below nominal (group shift is real), so
any writeup must quote worst-group numbers next to pooled ones. The conformal-upper queue improves CRITICAL precision
slightly but lowers CRITICAL+HIGH recall slightly; it is a trade-off, not a free win.

## v5.8 integration blueprint (future, not executed here)

1. Branch `v5.8` off `9e62176d74bf` in a new worktree; never amend or force-push `v5.7`.
2. Add a Pages route (for example `/shelter-posters/`) serving pre-rendered demo HTML cards produced by
   `--demo`; copy files byte-for-byte and pin them via the generator `manifest.json` sha256 values.
3. Add a Writeup addendum section "Calibrated triage for shelters" with the markdown table from `--format md`,
   stating that results are synthetic and quoting worst-shelter coverage.
4. If real-data intervals are wanted later, run the calibrator protocol on the competition data inside the Kaggle
   notebook only, keep IDs out of every exported artifact, and rerun the train-ID leak scan before publishing.
5. Keep both `C-DEM-1` holds untouched until the Kokoro weights question is resolved by its own item.

## Verification commands

```
python3 -I -B -W error test_pf58_impact.py
shasum -a 256 -c SHA256SUMS
```
