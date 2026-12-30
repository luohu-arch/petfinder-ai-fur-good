# v5.6 Pages release and Writeup diff reconciliation (Item 776)

Academic entry `luohu-arch`. Offline only: no network, no browser, no GPU, no ffmpeg, no Kokoro, USD 0, no push,
no deploy, no upload. `scripts/v56_pages_release_reconcile.py` is stdlib only and writes nothing except an optional
`--out` copy of its report.

## What it reconciles

1. Media. The verified v5.2.2 Unlisted demo link `https://youtu.be/_jWbi9JWWdo` (Item 571, release commit
   `35e7c9b2d41d`) is recorded with the pinned MP4 `8e29b8774057`, tagged `v5.2.2` and scoped as baseline media
   only. The link comes from the Item 571 release record; the repository launch card keeps its placeholder, and the
   verifier checks that the card still names the MP4 hash and does not carry the link. For v5.6 the report keeps
   `MP4_HOLD_PENDING_KOKORO`, `NEEDS_NATIVE_REVIEW`, `video_url: null` and no Kokoro render or upload claim.
2. Pages. A deterministic deployment manifest for `/v56/`, `/v56_share_studio/` and `/v56_portal/`: every file
   with its byte count and SHA-256, read from the frozen assets and compared with the pins and with each
   directory's own `MANIFEST.json`. Each deploy route is a new subdirectory (`PUBLISH_NEW_SUBDIR`).
   Zero-touch locks cover the live routes `/` (top-level files), `/v5/`, `/v51/` and `/v52/` (recursive), each with
   `mutate`, `overwrite` and `delete` set to `false` and a pinned tree digest.
3. Writeup. The v5.6 delta is read from the frozen Item 734 pack script with `ast` (never executed) and must
   rebuild the pinned `v56_writeup_delta.md` (`4,594 B`, `6c705026fcbb`). It is compared with the v5.2.2 draft
   `writeup/WRITEUP_V521_DRAFT.md`: both within `1,500` words, the v5.6 delta has no `[[PENDING_` placeholder, the
   draft has exactly its two known placeholders (filled on Kaggle only), both keep the model pin `bf84f90a4bc8`,
   the v5.6 delta has no video link while the hold stands and keeps `NEEDS_NATIVE_REVIEW`, and neither text has an
   at sign, a commercial cross-link or a train ID. Unique-word added, removed and shared counts are reported.

## Commands

Run with `python3 -I -B -W error scripts/v56_pages_release_reconcile.py <cmd>`. Exit codes: `0` pass, `1` a check
failed (JSON report on stdout), `2` refused (stdout empty, one `error:` line on stderr). There is no `--help`.

| Command | Arguments | Pass condition |
|---|---|---|
| `verify` | `--train-csv <abs file> [--out <abs new file>]` | `RELEASE_RECONCILE_GO`, same bytes every run |
| `simulate-matrix` | none | `MATRIX_GO`, same bytes every run |
| `redos-bench` | none | `REDOS_OK`: every probe median of 3 `<= 20 ms`, GC on and off |

`--train-csv` must be the pinned `train.csv` (sha12 `589f0edc5cac`, `20,588` RescuerID and PetID values); it is
read in place, never copied, and no ID is ever printed. `--out` must be a new file outside the competition dir.

Refusals (`rc 2`): unknown, missing, duplicate or valueless flags; relative or non-normalised paths, `..`,
control characters, a symlink in any path component (on macOS use `/private/tmp`, not `/tmp`), FIFOs, devices,
directories and other non-regular files (`lstat` first, then `O_NOFOLLOW | O_NONBLOCK` and an inode match).
Asset trees refuse symlinks, non-regular files, hard links, path traversal and duplicate or overlapping route
targets. Strict JSON refuses duplicate keys, `NaN` and more than 32 levels.

## Scanners

All scanners are linear: C-level string and bytes passes (`count`, `translate`, `split`, NFKC) and, for train IDs,
one set lookup per window of each ID length inside each letters-and-digits run. There are no regular expressions.

- At sign: the plain sign, fullwidth and small forms, numeric and named HTML entities and percent encoding.
- Commercial cross-links: the commercial handle and the long marketplace names on the letters-and-digits-only
  view (separators cannot split them), the short marketplace name as a whole word only (so ordinary code such as
  `gap if y` is not a hit), and the raw domain.
- Video markers on the NFKC-casefolded view: `youtu.be`, `youtube`, `vimeo` and video file extensions.

## Hold override

A cleared hold (`video_status`, `translation_status`, a v5.6 video link, or a render or upload claim) fails closed
with `HOLD_CLEARED_WITHOUT_OVERRIDE` unless an explicit override record is given to `check_media`. The record has
exactly `kind` (`hold-override`), `item`, `clears`, `evidence_sha256`, `signer` (`luohu-arch`) and `seal`, the
SHA-256 of the canonical JSON of the other fields. The seal is an integrity seal, not a cryptographic signature;
`verify` never passes an override, so on the real tree the holds can only stay.

## Tests

    python3 -I -B -W error -m unittest discover -s tests -p 'test_v56_pages_release_reconcile.py'

The tests print nothing, use temp dirs under `/private/tmp` (prefix `i776.`) that they remove, and use a
synthetic ID table (prefix `zq`, which no real hex ID has) instead of `train.csv`.

## Limits

The script cannot see the live site, the Pages deploy state or the video page. It does not deploy; the owner
publishes the three subdirectories next to the preserved routes after review.
