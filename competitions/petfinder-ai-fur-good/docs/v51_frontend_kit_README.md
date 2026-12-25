# PetFinder.my "AI Fur Good" v5.1: Track C+D frontend kit

> Repo copy (Item 377). The six modules below ship byte-for-byte in `web/v51/` (kit `SHA256SUMS` `eeeb4a2a4139`, 13/13 OK); the kit's own test suites stay with the sealed kit. Integration differs from the original plan in one way: v5.1 is a separate page at `web/v51/` that imports the unchanged `web/v5/` modules, so `web/v5/` and `web/index.html` stay byte-identical for rollback. Counts below are post-Delta-1 (`D1-N1` fixed). The N-6 Chrome Worker gate is now measured (see the end of this file).

Standalone, zero-dependency ES modules for the v5.1 UX, similar-text check, breed list, reliability plot, slider, impact ledger and strings (Item 368 spec, `38cd23a75ad3` / `222aea3fbc4b`). There is no network access, no CDN, no `innerHTML`, and no GPU. Everything uses integer sen. Academic entry, MIT.

## Files

| File | Exports (main) |
|---|---|
| `urgent_rescue_tier.js` | `bandFor` (R0 <0.30, R1 <0.45, R2 <0.60, R3; ±0.02 near-boundary), `listingCardModel`, `suggestTier` (draft, demo, integer sen; passes v5 `validateCampaign` C1–C7), `tierCardModel`, `batchRowV51` (adds `p_100d`, `band_100d`; drops `RescuerID`/`PetID`), `urgentOnly`. |
| `simhash_lsh_v51.js` | `normalizeText`, `simhash64` (codepoint char 4-grams, FNV-1a 64 in uint32 limbs, splitmix64, byte-lane counters, pure shingle memo), `findSimilarPairs` (4×16 LSH, H ≤ 3, complete by pigeonhole), `labelPairs` (same poster → `v51.dup_template`, else `v51.dup_cross`; row numbers + `dup_group` only), `encodePosterIds`, `handleWorkerMessage` (auto-wired in a module Worker), `perturbationGate` (C-I3), `wilson`. |
| `simhash_v51_ref.py` | Python stdlib twin, bit-identical on Unicode 13 text. |
| `breeds_v51.js` | `BREEDS` (307 = 241 dog + 66 cat, verbatim `breed_labels.csv`), `TOP30` (EN/BM/zh-Hans, 93.64% of rows), `breedOptions`, `breedLabel`, `checkBreedsL13` + `L13_BREED_LOANWORD_ALLOWLIST` (10 BM ids, zh none). |
| `reliability_plot_and_slider.js` | `binsFromPredictions`, `validateBins`, `eceFromBins`, `buildReliabilityModel`, `renderReliabilitySvg`, `mountReliabilityPlot` (title/desc + hidden table), `sliderGeometry`, `keyToSplit`, `createCompareSlider` (rAF, pointer capture, range mirror, reduced motion). |
| `ledger_v51.js` | `ledger_entry/1`: `buildLedgerEntry`, `appendEntry`, `validateLedgerEntry`, `validateLedger` (L1–L8), `ledgerView`, `ledgerCsv` (validates first, throws on any error), `csvCell` (RFC 4180 + formula neutralisation), `canonicalJson`, `sha256Hex`, `demoLedger`. |
| `i18n_v51_patch.js` | `STRINGS_V51` (30 keys × 3 = 90 strings, verbatim from the spec), `APP_ITEM_KEYS_V51` (`v5.item_foster_board_month`), `mergeStrings` (additive, throws on collision), `tV51`. |
| `WRITEUP_V51_DRAFT.md`, `delta_storyboard_26s.json` | Writeup draft (1,262 words, 5 `[[PENDING_*]]` fill-ins; filled version: `writeup/WRITEUP_V51.md`) and 26 s delta storyboard (5 shots, 65 narration words). |
| `golden_vectors_v51.json` | 28 SimHash + 5 FNV vectors and the demo ledger chain, used by both test suites. |
| `test_petfinder_v51_frontend_kit.mjs`, `test_v51_python.py` | Node (54 tests) and Python (4 tests) suites. |

## v5.1 single-writer merge (original plan; shipped as `web/v51/`, see the note at the top)

1. Copy the six `.js` modules into `web/v5/` unchanged. Inside the repo, `suggestTier` output goes straight to the existing `rm_campaigns_simhash.js` `validateCampaign`, and `checkBreedsL13` takes the existing `i18n_v5.js` `checkZeroEnglishLeakage`.
2. Strings: either build the table at load time with `mergeStrings(STRINGS)`, or (simpler to review) append the 90 strings to the three locale blocks and raise `EXPECTED_KEY_COUNT` from 123 to 153 and `EXPECTED_STRING_COUNT` from 369 to 459. Add `APP_ITEM_KEYS_V51` to the three blocks of `i18n_v5_app.js`. Re-run L13 and parity. The merged table must give `ok: true`, which this kit's tests already show.
3. Batch tab:
   - Create `new Worker(new URL("./simhash_lsh_v51.js", import.meta.url), { type: "module" })`. It must be same-origin: no `blob:` or `data:` workers.
   - Post `{ type: "simhash", id, texts }` with the description column only.
   - On the main thread, call `encodePosterIds(rescuerColumn)`, then `labelPairs(result, codes)`, and render `lines` with `t(line.key, line.vars)`.
   - Add the `dup_group` column, plus `p_100d` and `band_100d` from `batchRowV51`. Never add `RescuerID`.
   - Keep the shipped BigInt SimHash for campaign copy only.
4. Single Listing:
   - Once the sealed Track B head lands, call `listingCardModel(p30, p100)`.
   - When the band is R2 or R3, render the banner with `aria-live="polite"`.
   - The campaign action builds `suggestTier(band, listing)` as an editable draft.
   - Store `{key, vars}` in state and re-render on every locale change. Do not store pre-translated strings (the same pattern as the D1-N1 fix).
5. Breed selects: use `breedOptions(type, locale, { query })`, rendering group 2 as an `<optgroup>` labelled `t("v51.breed_other")` with `lang="en"` on each option. Breed 0 or any unknown id uses `t("v51.breed_unknown")`.
6. Studio: run `createCompareSlider({ canvas, before, after, range, label: t("v51.slider_label"), reducedMotion: matchMedia("(prefers-reduced-motion: reduce)").matches })` with the two cached `ImageBitmap`s.
7. Benchmarks: use `buildReliabilityModel(sealedBins, { t, slope, ece })` and then `mountReliabilityPlot`. Use only sealed numbers from `results_v51.json`; if a gate misses, show the measured value anyway.
8. Impact: run `ledgerView(demoLedger())`. The `v51.ledger_none_partner` banner stays until a `pilot` entry exists.
9. Bundle check: the six modules total 100,826 B unminified (37,138 B gzip-9), and `breeds_v51.js` is 16,484 B. Re-check the 320 KB budget after minification, together with `model_weights_v51.json` (249,087 B).

## Results measured here (Node 26 on a heavily loaded host; no browser was used)

- **72 KiB ReDoS** (25 adversarial inputs, `simhash64` including normalisation): worst cold 13.8–16.5 ms and worst steady 9.5–10.6 ms (`ß` × 73,728), against a 40 ms gate.
- **15k synthetic rows**: hash plus LSH took a median of 223–270 ms.
- **14,993 real `train.csv` descriptions**: 125–147 ms in Node on a lightly loaded host (340–470 ms under load average 35–54). This is down from 2.5 s for a first uint32 draft and about 3.0 s projected for the shipped BigInt kernel. The spec's 200 ms gate is for a headless-Chrome Worker; it was measured at integration (below).
- **Real `train.csv` recount** (char 4-grams, H ≤ 3, `minWords` 4 with the CJK exemption; counts only, local, no IDs kept): 2,852 pairs, of which 2,831 are same-poster templates and 21 are cross-poster.
  - Round 1 (`I-1`): the word guard counts spaces only, so a row with `MIN_CJK_FLAG = 8` or more Han/Kana/Hangul codepoints is now never skipped. This restores 8 space-less Chinese rows and 7 Chinese duplicate pairs; 59 pairs now involve CJK rows. The Python twin needs no change, because the guard is outside the hash.
  - With `minWords: 0` (spec-exact), 850 extra cross-poster pairs appear, all from 1–3-word texts. This is why `MIN_WORDS_FLAG = 4` (Latin one-liners only; CJK listings exempt) is the default and is documented as a deviation from the spec.
- **C-I3 gate on real data** (2,000 injected copies, seed 42): P = 0.9749, Wilson 95% [0.9658, 0.9817], so the gate passes.
  - Recall by perturbation: emoji 1.000, phone 1.000, punctuation 1.000, 1 typo 0.550, 3 typos 0.333, 2 BM/EN swaps 0.243 (macro 0.688).
- **Python parity**: normalisation matched JS on all 281,392 Unicode 13 codepoints under Python 3.9, 3.12 and 3.13.

## Verify

```sh
node test_petfinder_v51_frontend_kit.mjs        # V5_KIT_DIR overrides ../petfinder-v5-frontend-kit (sha-pinned)
PYTHONDONTWRITEBYTECODE=1 python3 -I -B -W error test_v51_python.py
shasum -a 256 -c SHA256SUMS
```

## N-6 headless Chrome Worker gate (measured at integration, Item 377)

`node scripts/verify_v51_chrome.mjs --train-csv <train.csv>`: Chrome 159 headless, `--host-resolver-rules="MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"`, throw-away profile, every non-loopback request failed and counted (0 seen), 10-core desktop at load average about 4.

- 15,000 synthetic rows (seed-61 generator): median 119.8 ms, p95 133.8 ms, min 118.3 ms, max 135.1 ms over 21 runs (round trip median 123.0 ms). **PASS** (< 200 ms).
- 14,993 real `train.csv` descriptions (local only): median 131.1 ms, p95 134.5 ms over 21 runs.
- Matrix 1440x900 and 390x844 x en / ms / zh-Hans: 6/6 pass (0 horizontal overflow on 4 tabs, 0 console errors, 0 `innerHTML` writes, R0–R3 + alert, R3 foster draft passes C1–C7, 307 breeds, reliability plot, slider keyboard, ranked and ledger CSV).

