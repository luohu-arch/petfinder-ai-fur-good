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
2. Pages. A deterministic deployment manifest for `/v56/`, `/v56_share_studio/`, `/v56_portal/` and (since Item
   801) `/v56_photo_enhancer/`: every file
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
as `{"bytes": int, "sha256": str}` with exact types (`6.0` and `true` are mismatches); `/v56_share_studio/`,
`/v56_portal/` and `/v56_photo_enhancer/` must also carry `video_status` and `translation_status`
(`PAGES_STATUS_MISSING`), pinned or not.

Strict JSON refuses duplicate keys, `NaN`, more than 32 levels and any number longer than 32 characters (the same
answer on Python 3.9, 3.12 and 3.13). Every float is also checked with `math.isfinite`, so an overflowing literal
such as `1e309` or `-1e309` (which `float()` turns into an infinity) is refused as `MALFORMED` on all three.

## Scanners

All scanners are linear: C-level string and bytes passes (`count`, `translate`, `split`, NFKD/NFKC) and, for
train IDs, one set lookup per window of each ID length inside each letters-and-digits run. The only regular
expression is one bracket character class (no alternation, no repetition, so no backtracking) searched once per
folded view.

The folded view used by every scanner (at sign, commercial, video, train ID, placeholder) is NFKC plus casefold
with every Unicode format character (category `Cf`: zero-width space, soft hyphen, bidi controls, tag characters)
removed through one cached translate table, so invisible characters cannot split a marker. Fast path: NFKC is
NFC of NFKD, and canonical composition only joins a pair whose second character is a known composition second
half. The character class holds those second halves (plus the Hangul medial and final jamo), every character
whose NFKD contains one, the Hangul syllables and every BMP `Cf` character, built once at import from the running
Python's Unicode tables (all decompositions sit below U+30000); every supplementary-plane character is in the
class as one range, so it stays a constant-time BMP lookup and such texts take the exact slow path. A non-ASCII
text with no match in that class is folded with NFKD, which equals NFKC for it; any other text takes the Cf
translate and full NFKC as before. The fast path runs NFKD and casefold in chunks of about 4,096 input characters
cut just before a starter (combining class 0, also for the first character of its NFKD; at most 16 characters
are tried per cut, else the rest is one piece), and casefold of any long folded view runs in 64 Ki character
chunks (case folding maps each character on its own), so an 18x expanding input never needs one full-size
scratch buffer. The unit tests check the equality for every code point below U+30000, for composing samples and
across chunk cuts, and `id_hits_ufdfa_18x_cap` now folds in about 5 ms instead of close to the 20 ms limit.

- At sign: on the folded view, the plain sign, fullwidth and small forms, decimal and hex HTML entities with any
  zero padding and with or without the semicolon, the named entity, percent encoding, the backslash escapes
  (four-digit `u` escape, `x` escape and the ES6 code point escape with any zero padding), and the spelled-out
  word in square, round, curly or angle brackets (matched with whitespace removed; the whitespace-free view is
  built whenever an opening bracket or both an `a` and a `t` occur). Because the view is folded, zero-width
  characters inside a form and fullwidth brackets, letters, digits or entities are caught too.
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
- Route assets: `.css` is the only extension exempt from the at-sign check (it carries at-rules). `.html`, `.json`,
  `.js` and other assets get every form, backslash escapes included. The one exception is the frozen
  `web/v56_share_studio/share_studio.js` line 79, the Share Studio's own at-sign filter list, which declares
  `AT_SIGNS` as a frozen array of three escape literals (the four-digit `u` escapes of U+0040, U+FF20 and U+FE6B).
  That exact line is stored as `JS_AT_CONSTANT` (built from parts, so this repo's own files never carry it) and is
  cut out before the scan only when the file is `JS_AT_FILE` (that exact path), the constant occurs there exactly
  once and it stands alone on its line (only spaces or tabs around it). Any other copy, a second copy, code on the
  same line, any other `.js` file or any other escape in that file is still an `AT_SIGN` finding.
- Media candidates (`check_media`): every string value and key except the pinned v5.2.2 link is joined with LF
  (at most 512 Ki characters in total, else `OVERSIZE`) and the video, at-sign and commercial scanners each run
  once on the joined text, so thousands of short strings cost one pass. A form split across two strings can only
  add a finding. The exemption removes exactly one string equal to the link, and only when the baseline holds that
  exact link, so an equal string anywhere else is still scanned. The walk keeps no paths and refuses a dict or list
  wider than the remaining node budget before touching any child (children are counted when their container is
  opened, so the stack never holds more than the budget), so a 500,000-item list is refused in microseconds.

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
Item 776 R0 blind-review finding (`I-1` to `I-5`, `N-1` to `N-3`); `Delta2Tests` reproduces each Delta-1 blind
re-review finding (`D1-I-1` to `D1-I-3`, `D1-N-1`, `D1-N-2`) with its fresh probes `f01` to `f11`.

## Item 801 DAG layer 4

Item 801 links the zero-upload photo enhancer from the portal. `DEPLOY_ROUTES` now has four routes: the
`/v56_portal/` pins moved to the resealed portal (`index.html` `3,191 B` `bf75bcf186ce`, `MANIFEST.json` `425 B`
`334fbdfeb768`, `app.css` unchanged `6cd6f291ced2`), and `/v56_photo_enhancer/` was appended with the four frozen
files of Item 786 D6 (`MANIFEST.json` `649 B` `825fc1d03652`, `app.css` `2,315 B` `0b730b57d3c4`, `enhancer.js`
`13,474 B` `491f2a90c87d`, `index.html` `4,002 B` `3cd6d3935eeb`; status keys required). `PRESERVE_ROUTES` is
byte-for-byte unchanged, 4 deploy plus 4 preserved routes stay well under `MAX_ROUTES`, and no scanner exemption
was added: `JS_AT_FILE` is still only `web/v56_share_studio/share_studio.js`. This is the top layer of the pin
graph (layer 0 pages, layer 1 portal, layer 2 photo enhancer verifier, layer 3 portal preflight, layer 4 this
file); no other verifier pins this file. Four Item 801 unit tests check the route table, the resealed portal
blob, that the photo enhancer pins agree with the layer-3 preflight (read with `ast`) and the unified writeup
budget and gate (`test_unified_writeup_budget_and_gate`).

Item 863 (v5.8 re-pin): Item 860 added the `New in v5.8` panel linking `../v58_shelter_posters/index.html`, so
the `/v56_portal/` pins moved again: `index.html` `3,678 B` `c774d69fcc46` (was `3,191 B` `bf75bcf186ce`) and
`MANIFEST.json` `425 B` `4656cce53f16` (was `334fbdfeb768`); `app.css` is unchanged. `PRESERVE_ROUTES`, the other
three deploy routes and every scanner rule are unchanged.

Item 890 (v5.9 promote/re-pin): added the `New in v5.9` panel linking `../v59_mondrian_triage/index.html`, so
the `/v56_portal/` pins moved to `index.html` `4,173 B` `86354055de40` and `MANIFEST.json` `425 B`
`f454b90d1174`; `app.css`, `PRESERVE_ROUTES`, the other three deploy routes and every scanner rule are unchanged.

Item 989 (PR1 v6.0 portal wire, local unpushed staging): applied PR1 P1..P5 to `web/v56_portal/index.html`
(`5,050 B` `3b9d7869b1b0`, linking `../v60_action_bridge/index.html`, `../v60_photo_coach/index.html`, and
`../v60_fundraising_poster/index.html`) and resealed `MANIFEST.json` (`425 B` `1580877503fd`); `app.css`,
`PRESERVE_ROUTES`, the other three deploy routes and every scanner rule are unchanged. Merge hold applies per
PR1 spec Section 0 (`merge == publish`: push/merge to `main` triggers `.github/workflows/pages.yml` and
publishes all of `web/`) until BM/ZH native review, real-phone/desktop smoke test, and Item 968 N1/N4 sign-off.

## Limits

The script cannot see the live site, the Pages deploy state or the video page. It does not deploy; the owner
publishes the four subdirectories next to the preserved routes after review.
