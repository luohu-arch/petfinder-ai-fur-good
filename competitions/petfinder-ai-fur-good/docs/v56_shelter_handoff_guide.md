# PetFinder v5.6 K3 shelter hand-off guide (offline ZIP, Malaysian shelter pilot)

Pure academic track. 0 GPU, 0 network, 0 storage, 0 timers, USD 0. This guide is for judges and for a small
Malaysian rescue shelter that wants to try the v5.6 page without internet. The page itself is the frozen
web/v56/* bundle (gate: scripts/v56_verify.py, V56_GO 14/14); the kit is built and checked by
scripts/v56_offline_zip.py (tests: tests/test_v56_offline_zip.py). Nothing in this guide has been run with a
real shelter yet.

## 1. What the shelter receives

One file, petfinder-v56-offline.zip (raw size capped at 393,216 B, the Item 673 K3 cap; the current build is
about 100 KiB, about 13 s at 64 kbit/s and about 3 s at 256 kbit/s). It unpacks into one folder:

| Entry | Role |
|---|---|
| index.html, app.css, core.js | first load (<= 65,536 B) |
| triage.js, model_v51.js, extras.js | loaded on demand from the same folder (full page <= 327,680 B) |
| MANIFEST.json | frozen byte and SHA-256 list of the 6 web assets (823 B) |
| README_SHELTER.txt | plain ASCII quick start, honesty labels, file sizes |
| SHA256SUMS | SHA-256 of every other entry (sha256sum -c works inside the folder) |

The 7 web files are byte-identical to web/v56/*; model_v51.js carries the frozen model (inner slice sha12
bf84f90a4bc8). Two builds give the same ZIP bytes (sorted entries, fixed 1980-01-01 date, deflate 9, mode 0644).

## 2. Zero-internet workflow

1. A volunteer with a laptop runs `build` once (it refuses unless the frozen page gate is V56_GO 14/14 with 0 of
   the 20,588 training IDs) and then `verify` on the written ZIP (V56_ZIP_GO).
2. The ZIP travels by USB cable, SD card, Bluetooth or a shared drive. No download link, no account, no store.
3. On the phone or PC: extract, open the folder, open index.html in a browser.
4. The page has no network code: its CSP sets connect-src 'none'; there is no fetch, storage or timer. Posters
   are saved on the device only.

## 3. 360 px phone and the 3-step flow

- Layout: one column at <= 400 px, 44px touch targets, no fixed width above 336 px, no hidden horizontal
  overflow (see docs/v56_ux_contract.md).
- Open triage, then the 3 required actions (cap 4):
  1. Make poster on a triage card (name, shelter and badge are prefilled; banner shows the SIM id).
  2. Choose a photo (a placeholder is drawn when none is chosen).
  3. Download poster (PNG).
- Listings are 12 synthetic cards SIM-0001..SIM-0012 plus one typed listing (TYPED-1). EN, BM and ZH copy.

## 4. Honesty labels

- NEEDS_NATIVE_REVIEW: BM and ZH copy has not been checked by a native speaker; no reviewer is named.
- UNMEASURED_PENDING_PILOT: shelter outcomes (time saved, copy acceptance M11) are not measured.
- [simulated]: money figures, donor sensitivity, triage bands and listings are synthetic.
- NOT_YET_RUN: opening the extracted folder from local files on a real 360 px Android phone, the real-phone
  scroll check and poster render time. Some Android file managers do not open local HTML; whether every
  browser runs the lazy scripts from a local folder under the page CSP is also NOT_YET_RUN.
- 0 of the 20,588 PetFinder training IDs appear in the page, the ZIP, this guide or the kit report.

## 5. Pilot outline (proposal, NOT_YET_RUN)

1. One shelter, one volunteer, one phone, one week; the ZIP is the only thing installed.
2. Record per poster: minutes from open to saved PNG, whether the poster was used, and any copy edits.
3. Collect no adopter or donor personal data; photos stay on the shelter phone.
4. Report every number as measured or UNMEASURED_PENDING_PILOT; never mix simulated and measured figures.

## 6. Kit commands

    python3.12 -I -B scripts/v56_offline_zip.py build --train-csv P --out /abs/path/petfinder-v56-offline.zip
    python3.12 -I -B scripts/v56_offline_zip.py verify --zip /abs/path/petfinder-v56-offline.zip --train-csv P
    python3.12 -I -B scripts/v56_offline_zip.py redos-bench

`--out` must be an absolute path outside every git work tree, with no `..`, no symlink and no existing file.
verify rejects symlink, traversal, backslash, absolute or duplicate entries, extra or missing files, sizes over
the caps (524,288 B raw, 1,048,576 B uncompressed, 16 entries), hash mismatches against SHA256SUMS or the frozen
web/v56 files, and any training-ID leak. A refusal exits 2 with one REFUSED line and nothing on stdout.
