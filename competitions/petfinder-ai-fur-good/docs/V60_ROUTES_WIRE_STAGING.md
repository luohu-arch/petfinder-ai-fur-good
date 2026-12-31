# PetFinder AI Fur Good v6.0 Routes Offline Staging Wire (Item 959 / 966 D1 / 979 D2)

- Status: **OFFLINE STAGING ONLY** (NOT yet promoted to live `web/v56_portal/` or `origin/main`).
- Branch: `feat/petfinder-v60-routes-wire` off base commit `21b4e6ca3415`.
- Initial wire commit `a9c59be52cbd`: strictly additive (`42/42` `A`-only files, `0 M / 0 D / 0 R`).
- Delta 1 (Item 966, closing Item 962 blind review `a11ca0e35fee`, `PASS_WITH_FIXES 0B / 2I / 4N`):
  strictly `2 M` files (`tests/test_v60_routes_wire.py` and `docs/V60_ROUTES_WIRE_STAGING.md`), zero
  changes to any of the 40 immutable staged files (`scripts/v60_routes/*` + `web/v60_*`).
- Delta 2 (Item 979, closing Item 974 R1 blind review `94f20801aa79`, `PASS_WITH_FIXES 0B / 1I / 1N`):
  strictly `2 M` files (`tests/test_v60_routes_wire.py` and `docs/V60_ROUTES_WIRE_STAGING.md`), zero
  changes to any of the 40 immutable staged files (`scripts/v60_routes/*` + `web/v60_*`). Fixes
  `Delta1Tests.setUpClass` on merged `main` checkouts (`checkout -q -B main`, try/except tmp cleanup),
  adds `Delta2Tests` merged-`main` full-suite regression, and documents the FF / merge-commit workflow
  assumption (Item 974 I3 + N5).
- Lane: pure academic `luohu-arch` (GitHub noreply id `72773552`). Offline CPU-only, pure Python stdlib,
  USD 0, 0 GPU, 0 network, 0 browser.
- Zero edits to `web/v56_portal/`, `web/v58_shelter_posters/`, `web/v59_mondrian_triage/`,
  `docs/KAGGLE_WRITEUP_V59_FINAL.md`, or any existing file or test.

## 1. Staged Inventory (Exact 42 Additive Files)

All paths under `competitions/petfinder-ai-fur-good/`:

1. **Vendored PACK949 (`scripts/v60_routes/`, 5 files, `PYC=0`)**:
   - Byte-exact mirror of `CLOSE_GO` `PACK949` (`petfinder-v60-trilingual-routes-pack`, `SHA256SUMS`
     `5b82e53dc9be`, 4/4 sorted `OK`):
     - `scripts/v60_routes/SHA256SUMS` (`5b82e53dc9be`)
     - `scripts/v60_routes/V60_ROUTES_RUNBOOK.md` (`82fa8202062d`)
     - `scripts/v60_routes/test_v60_routes_pack.py` (`017bfef2b266`)
     - `scripts/v60_routes/v60_fundraising_poster_gen.py` (`b7fa3f0c33fc`)
     - `scripts/v60_routes/v60_photo_coach_and_bridge_gen.py` (`ebd4998bc95a`)
2. **Staged Static Routes (35 files, rebuilt via vendored generators into a fresh temp dir and copied
   byte-exact)**:
   - `web/v60_fundraising_poster/` (22 files; sorted shasum tree `e0b1af4ed039`, manifest tree
     `fc7219d29a42`): `index.html`, `poster.js`, `poster.css`, `print.css`, `tokens.json`, `MANIFEST.json`,
     3 ASCII-escaped JSON string tables (`en`, `bm`, `zh`), and 12 pre-rendered `[simulated]` SVG samples
     plus `samples/index.html`.
   - `web/v60_photo_coach/` (10 files) and `web/v60_action_bridge/` (3 files; combined 13 files, sorted
     shasum tree `d1f87caac4be`, manifest tree `e6165850f400`): offline photo coach (`index.html`,
     `coach.js`, `coach.css`, `card.html`, `card.css`, `print.css`, 3 string tables, `MANIFEST.json`) and
     zero-script numeric bridge (`index.html`, `bridge.css`, `MANIFEST.json`).
3. **Staging Documentation & Wire Verification Suite (2 files)**:
   - `docs/V60_ROUTES_WIRE_STAGING.md` (this file)
   - `tests/test_v60_routes_wire.py` (pure stdlib, `AST(3,9)`, streaming `train.csv`, `RSS <= 60 MiB`)

## 2. Item 957 Blind Review Verdict (`CLOSE_GO`, `0B / 0I / 5N`)

Cross-model blind review `item957-petfinder-v60-routes-blind-review.md` (`16,289 B`, `c3513666407c`)
audited `PACK949` (`5b82e53dc9be`) and `item949-petfinder-v60-routes-pack-report.md` (`6,853 B`,
`bf1ced48fb84`) and issued verdict **CLOSE_GO (`0B / 0I / 5N`)** with zero Blocking or Important defects.
All 44 pack tests passed sequentially on Python 3.9.6, 3.12.14, and 3.13.18 (`28.30..34.92 MiB`), all 48 CLI
determinism runs exited 0 with `0 B` stderr, and independent G1..G7 red-team gates passed.

The five recorded Nits (`N1..N5`) are preserved verbatim for future promotion/polish decisions:

1. **N1 (`#2e6b3f` brand band vs v5.8 `STANDARD` hex -- designer decision note)**:
   - `PACK944` (`V60_RUBRIC_REDTEAM_AND_BLUEPRINT.md:109`, token `[K08]`) pins `colour.band = #2e6b3f` for
     every v6.0 fundraising poster, which coincides with the v5.8 `STANDARD` urgency colour in
     `scripts/v58_impact/trilingual_shelter_poster_gen.py:44`.
   - Functional R1 safety holds because v6.0 applies `#2e6b3f` unconditionally to 100% of posters regardless
     of queue state (zero mutual information with queue tier), refuses `#b3261e` / `#b35c00` and all tier
     words, and meets WCAG AA contrast (`6.38:1` white on `#2e6b3f`).
   - Preserved unchanged in this byte-exact staging wire; a designer may still select a fresh non-v5.8 brand
     hex before public release.
2. **N2 (Hardlink defense-in-depth)**: `safe_read()` (`v60_fundraising_poster_gen.py:193-226`) enforces
   `lstat`, `S_ISREG`, `O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC`, and `fstat` `(st_dev, st_ino)` re-checks, but does
   not reject `st_nlink > 1`. All pinned inputs are verified against full SHA-256 (or exact `HEAD_REF` +
   40-hex `HEAD_SHA`), so tampered hardlinks still fail closed (`rc=2`).
3. **N3 (`_load_shared` refusal formatting)**: `_load_shared()` in
   `v60_photo_coach_and_bridge_gen.py:32-49` fails closed (`rc=2`, `0 B` stdout) on symlink/FIFO sibling,
   but emits `0 B` stderr (no `REFUSED` line), omits the `fstat` identity check and `O_CLOEXEC`, and raises
   `FileNotFoundError` (`rc=1`) if the sibling is missing.
4. **N4 (`coach.js` stale bitmap on subsequent invalid upload)**: `onFile()` in `coach.js:93-130` disables
   `#b-save` when an unsupported MIME type or `> 25 MB` file is selected, without closing/nulling a prior
   `state.bitmap`; toggling `#f-crop` afterward re-runs `analyse()` on the prior bitmap and re-enables
   `#b-save`. UX edge case only (zero EXIF or network exposure).
5. **N5 (`poster.js` minor Python-JS validation delta)**: Python `validate_name()` rejects control
   characters (`ord(c) < 32` or `0x7f..0x9f`) while JS `validateName()` does not, and `<select>` controls
   attach only `input` rather than `input` + `change`.

## 3. Invariants, Vendored Suite Usage & Honest Caveats

- **Pre-v5.9 C-DEM-1 baseline intact (`75/5`)**: `MP4_HOLD_PENDING_KOKORO` (75) and
  `HOLD_KOKORO_WEIGHTS_MISSING` (5) remain untouched in the pre-v5.9 tracked baseline, and both hold strings
  are carried in all three v6.0 route `MANIFEST.json` files, `web/v60_action_bridge/index.html`, and this
  document.
- **Snapshot grounding (`4dd9b9043f62`)**: `/v60_action_bridge/` derives all figures from the v5.9 Mondrian
  snapshot (`0.8713 -> 0.8929`, spread `7.02 pp -> 0.88 pp`, `no_photo 0.8731` at `n=323`, `healthy_photo
  0.8974 < 0.90` target, 5 folds) and states honestly that a photo does not fix the model.
- **Privacy firewall**: `0/20,588` raw/casefold/NFKC train-ID hits across all 42 staged files against
  `train.csv` (`589f0edc5cac`: 14,993 `PetID` + 5,595 `RescuerID`).
- **Vendored PACK949 test suite (sealed pre-merge record, Item 962 N1)**:
  - `scripts/v60_routes/` is a **sealed pre-merge record** (byte-exact mirror of `PACK949`, `5b82e53dc9be`).
    Do NOT add or modify any file inside `scripts/v60_routes/`, because `test_v60_routes_pack.py:622`
    asserts the exact 5-file directory listing (`4` pack files + `SHA256SUMS`).
  - Running `scripts/v60_routes/test_v60_routes_pack.py` directly in-place inside `scripts/v60_routes/` exits
    1 (`2F / 3E` of 44) because `test_v60_routes_pack.py:25-26` resolves `SCRATCH = dirname(PACK_DIR)` (which
    becomes `scripts/`, where the 6 frozen sibling packs and `item949` report do not reside). Note also the
    latent `REPO = "/Users/luogu/orca/kaggle-ops"` hard-code at `test_v60_routes_pack.py:27`: once `main`
    advances past `21b4e6ca3415` or `/v60_*` lands on `main`, `test_head_pin` (`:150-151`) and
    `test_routes_not_in_repo` (`:180-182`) will also fail in a mirror against live `REPO`; use
    `tests/test_v60_routes_wire.py` as the durable post-merge wire suite.
  - To run the sealed PACK949 suite cleanly (`44/44 OK`), copy the 5 vendored `scripts/v60_routes/` files
    into an isolated mirror directory alongside the 6 frozen sibling packs and `item949` report, then run:
    `python3 -I -B -W error -m unittest discover -s "$MIRROR/petfinder-v60-trilingual-routes-pack" -p 'test_*.py'`
- **Integration workflow assumption (Item 974 N5)**: `tests/test_v60_routes_wire.py` assumes
  fast-forward or true merge-commit integration keeping `WIRE_COMMIT` (`a9c59be52cbd`) as an ancestor of
  `HEAD` (`git merge-base --is-ancestor`). Any squash or rebase merge rewrites commit history so
  `WIRE_COMMIT` is no longer an ancestor of `HEAD`, causing `test_git_diff_strictly_42_a_only` to fall
  back to the non-ancestor `BASE_COMMIT..HEAD` branch and `Delta1Tests`/`Delta2Tests` to skip
  (expected FF workflow only).
- **BM and ZH copy**: `NEEDS_NATIVE_REVIEW` until signed off by native Malaysian BM and Simplified Chinese
  reviewers.
- **Exported BM/ZH poster SVGs (Item 962 N4, inherited PACK949 design)**: exported BM and ZH poster SVGs
  (including the 8 pre-rendered BM/ZH samples in `web/v60_fundraising_poster/samples/`) carry NO
  `NEEDS_NATIVE_REVIEW` watermark; the review badge lives only in the page UI, `samples/index.html`, string
  tables, and manifests. Resolve before any GitHub Pages publish (either complete native sign-off first or
  add an export watermark).
- **Real-phone canvas EXIF & layout**: `NOT_YET_RUN`; G7 proves the pure-stdlib JPEG/PNG strip contract
  only.
- **Browser JS execution & download-revoke check (Item 962 Observation)**: offline static JS audit only
  (0-browser lane); live browser smoke tests remain a pre-promotion step and must explicitly verify blob
  downloads against the `URL.revokeObjectURL` `0 ms` timeout in `web/v60_photo_coach/coach.js:123` and
  `web/v60_fundraising_poster/poster.js:363` across target mobile and desktop browsers.
- **Shelter outcomes**: `UNMEASURED_PENDING_PILOT`; no shelter pilot has run and no adoption/donation impact
  is claimed.
- **Narrated video**: `MP4_HOLD_PENDING_KOKORO` (`HOLD_KOKORO_WEIGHTS_MISSING`); no narrated video exists.

## 4. Promotion Gate (Future Separate PR)

- **Merge-equals-publish warning (Item 962 N2)**: `.github/workflows/pages.yml` (`:4-6`, `:34`) triggers on
  every push to `main` and uploads the entire `competitions/petfinder-ai-fur-good/web` directory to GitHub
  Pages. Merging `feat/petfinder-v60-routes-wire` to `main` is therefore equivalent to publishing
  `/v60_fundraising_poster/`, `/v60_photo_coach/`, and `/v60_action_bridge/` live on GitHub Pages even while
  unlinked from `web/v56_portal/`.
- Hold any merge to `main` until all pre-promotion gates are complete: native BM/ZH review, real-phone and
  browser smoke tests (including the `URL.revokeObjectURL` 0 ms check), designer/product decisions on Item
  957 N1 (`#2e6b3f` brand band) and Item 962 N4 (BM/ZH export watermark vs native sign-off), and explicit
  re-pinning of portal manifests and preflight suites.
