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
control characters, a symlink in any path component (on macOS use `/private/tmp`, not `/tmp`), any existing
component whose spelling differs from the name listed in its parent (APFS resolves wrong case, so every component
is matched verbatim against `os.listdir`), FIFOs, devices, directories and other non-regular files (`lstat` first,
then `O_NOFOLLOW | O_NONBLOCK` and an inode match). `--out` is refused inside the competition dir by a casefolded
path comparison and by a `(st_dev, st_ino)` match of every parent against the competition dir (so `/tmp` aliases
and case variants are caught); the report is written with a short-write loop.

Asset trees refuse symlinks, non-regular files, hard links (deploy and preserved routes), path traversal, nesting
deeper than 16 levels and malformed route tuples. Route keys are normalised (`strip("/")`, casefold) and sources
casefolded; duplicate routes or sources and any ancestor/descendant overlap between deploy and preserved routes
(on the route and on the source) are refused, except below the top-level-files lock for `/`, which covers only
its own files. Recursive preserved routes also record every subdirectory in the tree digest, so adding or removing
even an empty directory is `PRESERVE_DRIFT` when pinned. Each deploy `MANIFEST.json` must list exactly its files
as `{"bytes": int, "sha256": str}` with exact types (`6.0` and `true` are mismatches); `/v56_share_studio/` and
`/v56_portal/` must also carry `video_status` and `translation_status` (`PAGES_STATUS_MISSING`), pinned or not.

Strict JSON refuses duplicate keys, `NaN`, more than 32 levels and any number longer than 32 characters (the same
answer on Python 3.9, 3.12 and 3.13).

## Scanners

All scanners are linear: C-level string and bytes passes (`count`, `translate`, `split`, NFKC) and, for train IDs,
one set lookup per window of each ID length inside each letters-and-digits run. There are no regular expressions.

The folded view used by the commercial, video, train-ID and placeholder scanners is NFKC plus casefold with every
Unicode format character (category `Cf`: zero-width space, soft hyphen, bidi controls, tag characters) removed
through one cached translate table, so invisible characters cannot split a marker.

- At sign: the plain sign, fullwidth and small forms, decimal and hex HTML entities with any zero padding and with
  or without the semicolon, the named entity, percent encoding, backslash escapes, and the spelled-out word in
  square, round, curly or angle brackets (matched with whitespace removed).
- Commercial cross-links: the commercial handle and the long marketplace names on the letters-and-digits-only
  view (separators cannot split them); the short marketplace names as whole words, also after removing hyphens,
  underscores and Unicode dashes, and with digits or a commercial suffix glued on (so ordinary code such as
  `gap if y` and words such as `contract` are not hits); and the raw domain.
- Video markers on the folded view: `youtu.be`, `youtube`, `vimeo` and video file extensions.
- Placeholders: `[[PENDING_` is counted on the folded, whitespace-free view with no hit cap (lowercase, fullwidth
  and spaced forms count). The v5.2.2 draft must hold exactly its two placeholders once each, none unclosed, and
  no folded placeholder beyond the exact ones.
- Train IDs: runs are first cut to the characters the IDs use (hex for the real table), so text that NFKC expands
  into other letters adds no windows.
- Strict text (the three own files): pure ASCII without C0 controls or DEL other than tab and LF, LF only,
  `max_col <= 120`, final LF, and every at-sign form.
- Route assets: `.css` is the only extension exempt from the at-sign check (it carries at-rules). `.html`, `.json`
  and other assets get every form; `.js` gets every form except the backslash escapes, because the frozen share
  studio script carries an escaped at sign inside its own at-sign filter list.

## Hold override

A cleared hold (`video_status`, `translation_status`, a v5.6 video link, or a render or upload claim) fails closed
with `HOLD_CLEARED_WITHOUT_OVERRIDE` unless an explicit override record is given to `check_media`. The record has
exactly `kind` (`hold-override`), `item` (a non-empty ASCII-digit string), `clears`, `evidence_sha256`, `signer`
(`luohu-arch`) and `seal`, the SHA-256 of the canonical JSON of the other fields; every field must be an exact
`str` (or a list of exact `str` for `clears`), so objects that compare equal to anything are rejected. A given
override is always validated, even when no hold is cleared. Candidate values are type-checked first with an
iterative walk (at most 32 levels and 10,000 nodes). The seal is an integrity seal, not a cryptographic signature;
`verify` never passes an override, so on the real tree the holds can only stay.

## Tests

    python3 -I -B -W error -m unittest discover -s tests -p 'test_v56_pages_release_reconcile.py'

The tests print nothing, use temp dirs under `/private/tmp` (prefix `i776.`) that they remove, and use a
synthetic ID table (prefix `zq`, which no real hex ID has) instead of `train.csv`. `Delta1Tests` reproduces each
Item 776 R0 blind-review finding (`I-1` to `I-5`, `N-1` to `N-3`).

## Limits

The script cannot see the live site, the Pages deploy state or the video page. It does not deploy; the owner
publishes the three subdirectories next to the preserved routes after review.
