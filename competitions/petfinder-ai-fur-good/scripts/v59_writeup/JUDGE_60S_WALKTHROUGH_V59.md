# AI Fur Good v5.9: judge quick walkthrough

Start at the live site root: `https://luohu-arch.github.io/petfinder-ai-fur-good/`

Release: `LIVE_GO V59 cef48668f8c1`, deployed by `pages.yml` run `52971726325`. All 10 routes below returned
HTTP 200 and matched the repository bytes in the Item 902 live check. No step needs a login, an upload or a
download; nothing is tracked.

## Click path (about one screen per step)

1. Site root `/`: the original AI Fur Good page. Change the path to `/v56_portal/` to open the judge portal.
2. Portal `/v56_portal/`: the start page. It links the three v5.6 tools, the v5.8 posters, the v5.9 triage
   report and the earlier versions, and ends with an "Honest status" section.
3. v5.8 posters `/v58_shelter_posters/`: pick any row and open one HTML card. There are 54 files (27 cards x HTML
   and SVG) in English, Bahasa Melayu and Simplified Chinese, all built from synthetic profiles `SYN-MY-0001` to
   `SYN-MY-0003` (`[simulated]`). BM and ZH copy is `NEEDS_NATIVE_REVIEW`; the QR box encodes nothing.
4. v5.9 triage card `/v59_mondrian_triage/`: read the per-shelter-tier coverage chart. Pooled calibration
   (`baseline_abs`) leaves the worst tier at 0.8713; tier-wise Mondrian calibration (`mondrian_tier`) lifts it
   to 0.8929 with mean width 3.1040 and cuts tier spread from 7.02 pp to 0.88 pp (5-fold GroupKFold by hashed
   `RescuerID`, N=14993, base QWK 0.3061, MAE 0.9449, long-stay Brier 0.1735, ECE 0.0098).
5. Same page, warning box: the `no_photo` subgroup reaches only `no_photo 0.8731` in the best arm, below the
   0.90 target. This is disclosed on purpose.
6. `/v59_mondrian_triage/MANIFEST.json`: `staged_only` is false and both holds are listed.
   `/v59_mondrian_triage/mondrian_eval_snapshot.json` is the full evaluation output (`4dd9b9043f62`).
7. Optional: `/v56/` (shelter workflow), `/v56_share_studio/` (card editor), `/v56_photo_enhancer/` (zero-upload
   photo enhancer), and the earlier `/v5/`, `/v51/`, `/v52/` routes for comparison.

## Live now vs pending

| Item | Status |
|---|---|
| 10 routes, 6 manifests, 54 poster files | live, byte-verified in Item 902 |
| v5.9 Mondrian triage report and snapshot | live, `staged_only=false` |
| Narrated demo video | `MP4_HOLD_PENDING_KOKORO` (with `HOLD_KOKORO_WEIGHTS_MISSING`); no video link anywhere |
| Shelter pilot outcomes | `UNMEASURED_PENDING_PILOT` |
| Real-phone checks of the pages | `NOT_YET_RUN` |
| BM and ZH native review | `NEEDS_NATIVE_REVIEW` |

## Honest limitations

- `no_photo` coverage is `0.8731`, under the 0.90 target, because each tier-by-photo cell holds about 16 pets per
  fold.
- QWK `0.3061` is modest; the tool is a triage aid for human effort, not a promise of adoption.
- Shelter tiers come from full-snapshot listing counts (no intake dates in `train.csv`); an unseen rescuer
  defaults to the `singleton` tier.
- Triage queue gains are out-of-fold figures on historical listings, not observed adoptions.
- All pets, posters and people on the pages are `[simulated]`; no real adoption, user or quote is claimed.
- C-DEM-1 holds are kept at their `75/5` baseline (`MP4_HOLD_PENDING_KOKORO` 75, `HOLD_KOKORO_WEIGHTS_MISSING` 5).
- `0/20,588` raw train IDs were found across 101 live URLs.
