# PetFinder AI Fur Good v6.0 routes pack: PR2 + PR3 runbook (Item 949)

- Lane: pure academic `luohu-arch` (GitHub noreply id `72773552`). Offline, CPU only, pure Python standard
  library, USD 0, 0 GPU, 0 network, 0 browser, 0 git writes. Standalone: nothing here edits kaggle-ops main,
  the live `web/` routes or the writeup docs.
- Source blueprint: PACK944 `petfinder-v60-rubric-redteam-blueprint` (SHA256SUMS `369285e7bf06`), sections 4.1
  (poster, PR2), 4.2 (photo coach, PR3) and 4.3 (action bridge, PR3).
- Grounding: kaggle-ops `HEAD 21b4e6ca3415` (read-only). Bridge figures come from the v5.9 eval snapshot
  `competitions/petfinder-ai-fur-good/web/v59_mondrian_triage/mondrian_eval_snapshot.json`, SHA-256 prefix
  `4dd9b9043f62`, produced by the PACK873 calibrator (SHA256SUMS `643cf05f4aff`).
- Invariants carried unchanged: C-DEM-1 holds `75/5` (`MP4_HOLD_PENDING_KOKORO` 75,
  `HOLD_KOKORO_WEIGHTS_MISSING` 5); honest disclosure `no_photo 0.8731`; train-ID firewall `0/20,588`.

## 1. Files

| File | Role |
|---|---|
| `v60_fundraising_poster_gen.py` | PR2 generator for `/v60_fundraising_poster/`; also the shared safety helpers |
| `v60_photo_coach_and_bridge_gen.py` | PR3 generator for `/v60_photo_coach/` and `/v60_action_bridge/` + EXIF gate |
| `test_v60_routes_pack.py` | sealed suite: gates G1 to G7, hygiene, AST 3.9, refusals, tamper, seal |
| `V60_ROUTES_RUNBOOK.md` | this runbook |
| `SHA256SUMS` | sorted SHA-256 of the four files above |

Generated output (not stored in the pack; rebuilt byte-identically on demand):

| Route | Files | Notes |
|---|---:|---|
| `v60_fundraising_poster/` | 22 | index, poster.js, 2 CSS, tokens.json, 3 tables, 12 SVG samples + list, MANIFEST |
| `v60_photo_coach/` | 10 | index, coach.js, 3 CSS, card.html (A4), 3 string tables, MANIFEST |
| `v60_action_bridge/` | 3 | index.html (zero script), bridge.css, MANIFEST.json |

Every route carries a `MANIFEST.json` with per-file SHA-256, the CSP, the C-DEM-1 hold strings and the
review status. Every generated file is pure ASCII (Chinese text as numeric references or `\u` escapes), LF only,
max_col 119, zero double less-than, and zero at-sign except the single CSS page rule in each `print.css`
(required for the A4 page size; the generator source writes it as an escape, so no source file holds one).

## 2. CLI usage

Every command runs with `-I -B -W error`. Successful modes print a deterministic report to stdout and nothing
to stderr. Every refusal (pin mismatch, symlink, FIFO, missing file, unsafe out-dir, rule violation) exits 2
with 0 B on stdout and one `REFUSED` line on stderr.

```sh
PACK="$SCRATCH/petfinder-v60-trilingual-routes-pack"
python3 -I -B -W error "$PACK/v60_fundraising_poster_gen.py" --emit-manifest
python3 -I -B -W error "$PACK/v60_fundraising_poster_gen.py" --verify-pins
python3 -I -B -W error "$PACK/v60_fundraising_poster_gen.py" --selftest
python3 -I -B -W error "$PACK/v60_fundraising_poster_gen.py" --build --out-dir /tmp/v60_poster_out
python3 -I -B -W error "$PACK/v60_photo_coach_and_bridge_gen.py" --emit-manifest
python3 -I -B -W error "$PACK/v60_photo_coach_and_bridge_gen.py" --verify-pins
python3 -I -B -W error "$PACK/v60_photo_coach_and_bridge_gen.py" --selftest
python3 -I -B -W error "$PACK/v60_photo_coach_and_bridge_gen.py" --build --out-dir /tmp/v60_coach_out
```

Options: `--repo` (default `/Users/luogu/orca/kaggle-ops`), `--scratch` (default: the parent of the pack).
`--verify-pins` checks the kaggle-ops HEAD ref from `.git` files (no git process, no lock), the 6 frozen pack
SHA256SUMS pins and every listed member, and (PR3 generator) the snapshot SHA-256 plus all 9 bridge figures.
`--build` verifies the same pins first, then refuses an out-dir that exists and is not empty, is a symlink or a
file, has no parent, is SCRATCH, HOME or `/`, or sits at or below kaggle-ops, this pack or any frozen pack.
Pinned reads use `lstat`, then `open(O_RDONLY|O_NOFOLLOW|O_NONBLOCK)` and an `fstat` identity re-check.

## 3. Reproduce

```sh
cd /private/tmp
for py in /usr/bin/python3 python3.12 python3.13; do
  /usr/bin/time -l "$py" -I -B -W error -m unittest discover -s "$PACK" -p 'test_*.py'
done
(cd "$PACK" && shasum -a 256 -c SHA256SUMS)
```

The suite needs the read-only kaggle-ops checkout (HEAD `21b4e6ca3415`, local `data/raw/train.csv` with
SHA-256 prefix `589f0edc5cac`) and the 6 frozen sibling packs. It never skips: a missing input is a failure.

## 4. Gates

| Gate | What the suite proves |
|---|---|
| G1 | HEAD pin, 6 frozen pack pins, snapshot pin, tracked files clean, C-DEM-1 baseline `75/5`, no new route in repo |
| G2 | both hold strings in generators, runbook, all 3 MANIFEST files and the bridge; zero forbidden claims |
| G3 | `0/20,588` train-ID scan (raw, casefold, NFKC views) over pack files, all 35 route files and the report |
| G4 | CSP + `no-referrer` on all 5 pages; zero external URLs; zero network or storage APIs; bridge has no script |
| G5 | every `data-fig` value on `/v60_action_bridge/` equals the figure recomputed from snapshot `4dd9b9043f62` |
| G6 | poster rules R1 to R5 on 12 samples and the string tables, with negative tamper controls |
| G7 | synthetic JPEG with APP1 Exif, TIFF header, GPS IFD and sentinel bytes is stripped to IHDR/IDAT/IEND only |

The only `http` string in any generated file is the SVG namespace identifier `http://www.w3.org/2000/svg`
(needed for standalone SVG files and the SVG download); it is never fetched, and G4 allowlists exactly it.

## 5. Poster rules (PR2, blueprint 4.1)

- Formats: whatsapp 1080 x 1080, instagram 1080 x 1350, xiaohongshu 1242 x 1660, a4_print 2480 x 3508.
- Tokens: margin 60, band height 150, type 64/40/30/22 (fine print never below 22), bg `#fffaf2`, ink
  `#222222`, fine `#555555` (7.17:1), neutral brand band `#2e6b3f` on every poster.
- R1: no queue tier text, tier colour (`#b3261e`, `#b35c00`) or urgency word on any public poster.
- R2: no wait-time interval and no adoption prediction on any poster (day, week and month ranges are refused).
- R3: optional MYR goal, whole number 1 to 100,000; bank, payment, account, phone, email and URL strings are
  refused; the QR box is a labelled placeholder that encodes nothing.
- R4: fixed safety line, EN source "Donate only through the shelter's official channel and verify in person.",
  plus BM and ZH versions marked `NEEDS_NATIVE_REVIEW`.
- R5: one ASCII-escaped JSON table per language with `key`, `text`, `review_status`, `reviewer_initials`; a
  missing key, an EN fallback, an English leak word in BM or Latin text in ZH fails the build.
- Honest note on colour: the v5.8 STANDARD tier colour is the same hex as the brand band (`#2e6b3f`). v6.0
  uses that band on every poster regardless of queue state, so it carries no queue signal; only the CRITICAL and
  HIGH colours are refused. A designer may still pick a different brand colour before release.
- Export: SVG via `XMLSerializer`, PNG via canvas `toBlob`, print via the browser dialog and `print.css`;
  fixed names `v60-poster-<fmt>-<lang>.svg|png`; every object URL is revoked after use.

## 6. Photo coach and EXIF gate (PR3, blueprint 4.2)

- Three steps with pinned thresholds: light mean 70 to 190 with at most 5 % clipped pixels (luma at most 5 or
  at least 250), focus Laplacian variance at least 60.0, framing 1:1, 4:3 or 3:4 within 2 %; analysis on a copy
  scaled to at most 512 px. Hints say "retake"; they never promise an outcome.
- File input accepts PNG, JPEG and WebP only (max 25 MB); decoding uses `createImageBitmap`; export is a canvas
  PNG with the fixed name `v60-photo-coach.png`; the page states "Camera data such as location is removed on
  export."
- EXIF gate (pure stdlib): the PR3 generator builds a real baseline JPEG (SOF0, Huffman, DC-only blocks) with
  APP0, an APP1 `Exif` segment (big-endian TIFF header, IFD0 with an ImageDescription sentinel, a GPS IFD with
  latitude, longitude and a GPSProcessingMethod sentinel) and a COM sentinel. A minimal decoder turns it into
  pixels and the export path writes a fresh PNG. The gate asserts IHDR/IDAT/IEND only, zero `eXIf`, `tEXt`,
  `iTXt`, `zTXt`, zero APP1 or `Exif` bytes, zero sentinel bytes, and identical pixels. A PNG fixture with all
  four metadata chunks is stripped the same way. Apple ImageIO (`sips`) decoded the fixture to the expected
  grey levels during development (manual check, not part of the suite).
- Caveat: browser canvas re-encode on real phones is `NOT_YET_RUN`; the gate covers the export contract only.

## 7. Action bridge (PR3, blueprint 4.3)

Static page, zero scripts, every figure inside a `data-fig` span and re-derived from the pinned snapshot:
`0.8713 -> 0.8929` worst-tier lift, tier spread `7.02` pp to `0.88` pp, `no_photo 0.8731` (n=323),
`healthy_photo 0.8974`. The healthy-photo figure is also under the 0.90 target, so the page says a photo does
not fix the model; it only moves a listing out of the smallest, least certain group. Wording is "listing-count
tier". Synthetic queue rows are tagged `[simulated]`; shelter outcomes are `UNMEASURED_PENDING_PILOT`. The page
links `../v60_photo_coach/` next to the `no_photo` figure and `../v60_fundraising_poster/` next to the queue
explanation. A drift in any snapshot value, or a photo cohort at or above the target, makes the build refuse.

## 8. Native-review checklist (BM and ZH stay `NEEDS_NATIVE_REVIEW` until signed)

1. Title, goal line, safety line and photo tips read naturally to a Malaysian reader (BM: Malaysian usage, not
   Indonesian; ZH: Simplified Chinese as used in Malaysia).
2. No guilt or shaming language, no "last chance" or euthanasia framing, no medical claims.
3. Numbers use the same digits and `MYR 5,000` format in all three languages.
4. ZH lines wrap at character boundaries; long BM words do not overflow the 960 px text width.
5. Each reviewed entry gets `review_status: NATIVE_REVIEWED` and 2 to 4 capital initials; until then the badge
   stays visible and the status stays `NEEDS_NATIVE_REVIEW`.

## 9. Honest caveats

- BM and ZH copy (poster tables, photo card, bridge summaries): `NEEDS_NATIVE_REVIEW`.
- Real-phone canvas EXIF check and real-phone layout check: `NOT_YET_RUN`.
- JavaScript was not executed in a browser in this offline lane; the JS mirrors the Python layout and rule code,
  and the Python side is what the suite tests. Browser smoke tests are a release step.
- Shelter outcomes and any effect of posters or photos on adoptions: `UNMEASURED_PENDING_PILOT`.
- Video: `MP4_HOLD_PENDING_KOKORO`; TTS weights: `HOLD_KOKORO_WEIGHTS_MISSING`. No narrated video exists.
- Must not do: retrain, change a v5.9 number, publish any adoption, donation or shelter count, add a quote,
  add fonts, CDNs, analytics, submitting forms or third-party embeds.

## 10. Clean PR2 / PR3 integration into a future kaggle-ops branch

Not done here (0 git writes). Steps for a future branch cut from `main` at or after `21b4e6ca3415`:

1. PR2: `git switch -c v60-pr2-poster`; build with
   `--build --out-dir <fresh dir>`, copy `v60_fundraising_poster/` to `web/v60_fundraising_poster/`; vendor
   `v60_fundraising_poster_gen.py` plus this pack `SHA256SUMS` under `scripts/v60_poster/`; add a wire test that
   re-runs the generator and compares the route MANIFEST; gates G3, G4, G6.
2. PR3: `git switch -c v60-pr3-coach-bridge` from main after PR2; copy `v60_photo_coach/` and
   `v60_action_bridge/` into `web/`; vendor the PR3 generator under `scripts/v60_routes/`; gates G3, G4, G5, G7.
3. Keep every existing route byte-identical; link the new routes only from the PR1 portal (a separate PR) and
   from the bridge page. Re-run the C-DEM-1 `75/5` and `0/20,588` gates in the release job.
4. Rollback: delete the new route directories and their portal links; fast-forward only, no force push.
