# v5.6 Writeup submission pack (Item 734)

`scripts/v56_writeup_submission_pack.py` is a stdlib-only, offline, text-only helper that turns the Item 701
Writeup delta into a sealed, judge-reproducible submission pack. It closes the Item 730 finding `D-5`: the
privacy paragraph said the page runs without any timer, while the page has an opt-in manual stopwatch. The sentence now
reads "no background timers (an opt-in manual stopwatch shows minutes on screen only and stores nothing)".
Nothing else in the delta changes: every pinned byte figure and hash (`42,704 B`, `302,448 B`, `103,183 B`,
`42522554dc85`, `bf84f90a4bc8`, ...), `SIM-0001`/`SIM-0003`, `14 of 14` and the 4 honesty labels
(`NOT_YET_RUN`, `UNMEASURED_PENDING_PILOT`, `NEEDS_NATIVE_REVIEW`, `[simulated]`) stay verbatim. The whitespace-
collapsed delta with the fix reverted hashes to the Item 701 block (pin `ITEM701_TOKENS_SHA256`).

The demo video stays `MP4_HOLD_PENDING_KOKORO`: the pack carries no video link, no testimonial, no invented
timing and no shelter count. Item 709 finding `N-3` (cue 33) stays deferred to the Kokoro re-render.

The frozen judge kit `scripts/v56_judge_kit.py` (Item 722, commit `fb0e3ea36b42`, SHA-256 `7b423561714a`) is
loaded read-only: its bytes are read once through an `O_NOFOLLOW` descriptor, checked against the pin and run
from memory (no bytecode written). A changed kit is refused (`rc 2`). Its scanners (writeup gate, claim view,
timing, testimonial, shelter count, URL, PII, train IDs, strict JSON, safe paths) are reused unchanged.

No network, no downloads, no ffmpeg, no GPU, no binary output, no regular expressions of its own.

## Commands

Run from `competitions/petfinder-ai-fur-good` with `python3 -I -B scripts/v56_writeup_submission_pack.py <cmd>`.
Paths follow the judge kit rules: absolute, normalised (no `.`, `..`, `//`, trailing `/`), no control
characters, no symlink in any component (on macOS use `/private/tmp`). Exit codes: `0` pass, `1` a check failed
(JSON report on stdout), `2` refused (bad command line, unsafe path, changed judge kit or unreadable input; stdout
empty, one `error:` line on stderr).

| Command | Arguments | Pass condition |
|---|---|---|
| `emit-writeup-pack` | `--out-dir <dir> [--train-csv <file>]` | `WRITEUP_PACK_GO` |
| `verify-writeup-pack` | `--pack-dir <dir> --train-csv <file>` | `WRITEUP_PACK_GO` |
| `simulate-pack-matrix` | `[--fs-dir <empty dir>]` | `PACK_MATRIX_GO`, same digest on every run |
| `redos-bench` | none | `REDOS_OK`: every probe dual-GC median `<= 25 ms` |

### emit-writeup-pack

Writes 4 files into a new or empty directory that is not a symlink and lies outside every git checkout or
worktree (files created with `O_EXCL | O_NOFOLLOW`; output bytes identical on every run):

- `v56_writeup_delta.md`: the Writeup delta between `<!-- WRITEUP-V56-DELTA-BEGIN -->` and
  `<!-- WRITEUP-V56-DELTA-END -->` (`702` words, cap `1,500`), ready to paste.
- `v56_judge_repro_manifest.json`: live page facts (`7/7` files with bytes and SHA-256 prefixes, first load and
  full page with caps, gate `V56_GO` `14 of 14`), the shelter ZIP (`103,183 B`, full SHA-256, 9 entries,
  `306,071 B` unpacked, outside git), the video block (`MP4_HOLD_PENDING_KOKORO`, `video_link` `null`, cue 33
  `N3_OPEN_DEFERRED` with its integer cue bounds), the writeup facts (SHA-256, words, label counts, `D-5`
  `CLOSED`), the train-ID firewall, the reproduction commands (this pack, the frozen kit's `check-writeup`,
  `verify-kokoro-plan`, `simulate-kit-matrix`, ZIP hash and integrity) and the owner steps.
- `v56_judge_repro_manifest.md`: the same manifest for people.
- `SHA256SUMS`: the 3 files above, in that order.

Before writing, the pack is verified in memory exactly as below (with `--train-csv`, also against the train IDs);
any finding gives `WRITEUP_PACK_HOLD` and nothing is written.

### verify-writeup-pack

The pack dir must list exactly the 4 file names (exact case, so `V56_WRITEUP_DELTA.MD` on a case-insensitive
volume is `PACK_FILE_SET`); each file is a regular file opened with `O_NOFOLLOW` and capped at `65,536 B`
(`SHA256SUMS` at `4,096 B`). A symlinked file or dir is refused (`rc 2`). Findings:

- `PACK_FILE_SET`, `OVERSIZE`, `SEAL_FORMAT`, `SEAL_MISMATCH`, `PACK_NOT_CANONICAL` (bytes differ from the
  deterministic pack), `NOT_UTF8`.
- `WRITEUP_<code>`: any finding of the frozen kit's `check_writeup_text` (`WORD_LIMIT`, `MISSING_LABEL`,
  `MISSING_FACT`, `STALE_FACT`, `UNKNOWN_BYTE_FIGURE`, `TIMING_CLAIM`, `TESTIMONIAL`, `SHELTER_COUNT`, `URL`,
  `PII`); the pack requires `WRITEUP_GO`.
- `MISSING_PIN` (15 pinned tokens), `BARE_NO_TIMERS` (the bare two-word phrase in any case, dash, NFKC or
  whitespace form), `D5_FIX_MISSING`, `MP4_LINK_WHILE_HOLD` (`.mp4`, `.mov`, `.webm`, `.mkv`, video hosts).
- `MANIFEST_*`: strict JSON (duplicate keys, NaN, depth and size refused as `MANIFEST_MALFORMED`); schema, item,
  kind and release commit; `MANIFEST_MP4_STATUS` unless the video is `MP4_HOLD_PENDING_KOKORO`;
  `MANIFEST_MP4_LINK` unless `video_link` is `null`; ZIP facts; live URL; writeup SHA-256; and every string value
  scanned for timing claims, testimonials, shelter counts, URLs, PII, the bare phrase and video links.
  `MANIFEST_MD_*` applies the same scans to the Markdown manifest.
- `TRAIN_ID`: any of the `20,588` train IDs in any of the 3 files (case-sensitive, casefolded, NFKC-casefolded;
  the frozen kit's prefix-filtered `id_hits`; views above `65,536` characters are refused before any scan).

### simulate-pack-matrix

Runs fixed fixtures through `verify_blobs` with a synthetic `20,588`-ID table whose IDs start with `zq` (no real
train ID does): the valid pack; the bare-phrase regression and 2 obfuscated forms; `1,500` words (passes the cap)
and `1,501` (does not); each missing label; a testimonial, a first-person quote, digit and spelled-out timings,
a shelter count; an MP4 URL and an MP4 file name; a removed pin and a stale first-load figure; plain, NFKC and
upper-case train-ID leaks; manifest video link, ready status, testimonial, timing, ZIP bytes and a duplicate key;
the bare phrase in the Markdown manifest; seal mismatch and format; an extra file. Then filesystem fixtures: emit
twice (byte-identical), verify, and refusals (non-empty dir, relative, trailing slash, `..`, control character,
inside git, symlinked dir, missing dir, symlinked file) plus `PACK_FILE_SET` for an upper-case name, a missing
file, an extra file and an extra dir. Fixtures live in a private temp dir (prefix `i734.`) that is removed; with
`--fs-dir` that dir must be absolute, empty, symlink-free and outside git, and it is left empty. The digest
covers every case result and the pack hashes and is identical across runs.

### redos-bench

`>= 24` probes (48 after Delta-2) of `60,000` to `262,144` characters, each timed 3 times with the garbage
collector on and 3 times off; the larger median must be `<= 25 ms`: bare-phrase floods (plain, glued, near, dashed,
spaces, zero-width,
fullwidth, combining marks, over the cap), D-5 fix, video markers, pins, copy scans (timing, number words,
quotes), `SHA256SUMS` floods, manifest nesting, strings and an unclosed string, and `id_hits` on `64 KiB` ASCII
(frozen kit and pack wrapper) with `128 KiB` and `256 KiB` inputs refused at the `65,536`-character view cap.

## Tests

    python3 -I -B -m unittest discover -s tests -p 'test_v56_writeup_submission_pack.py'

The tests write nothing to stdout, remove their temp dirs and need no network, no weights and no `train.csv`.

## Delta-1 hardening (Item 734 R0 blind review)

The R0 blind review (`0B / 4I / 3N`) found no blocker; Delta-1 closes all 7 findings without weakening a check.
The canonical pack bytes are unchanged (`v56_writeup_delta.md` `4,594 B` `6c705026fcbb`,
`v56_judge_repro_manifest.json` `4,269 B` `217e5e937401`, `v56_judge_repro_manifest.md` `2,718 B` `06dae81fe4c3`,
`SHA256SUMS` `277 B` `5d0e835bf427`).

- `I-1` One claim view per scan. `copy_findings` computes the frozen kit's `claim_view` once, then `_low` and the
  `-`-as-space view from it, and runs the kit's single-view helpers (`_timing_view`, `_testimonial_low`,
  `_count_low`, `_url_view`, `_pii_view`) plus the D-5, video and `MP4_READY` scans on those views (it used to
  build 7 views). `_writeup_findings` builds its own view once. `verify_blobs` validates the train-ID table once
  and computes the kit's prefix filter once per pack (`_id_scan`, the kit's `id_hits` steps from its unchanged
  helpers), instead of re-validating the `20,588`-ID table for every file. `redos-bench` adds 11 `d1_*` probes:
  `64 KiB` copy scans of fullwidth `a`, fullwidth timing, a fullwidth D-5 near miss, `U+00E9`, `U+4E00`,
  combining marks and Markdown punctuation; a `60,000`-character non-ASCII writeup and manifest; and
  `verify_blobs` with a `60,000 B` `U+00E9` and a `60,000 B` `U+4E00` Markdown manifest.
- `I-2` Exact shapes on public entry points; failures are `PackError` (or `Refused`), never a built-in exception.
  `manifest_md` needs exactly the `build_manifest` keys and builtin types at every level; `sums_bytes` needs a
  `dict` with `bytes` for every sealed file; `build_manifest` turns a UTF-8 or marker error into `PackError`;
  `copy_findings` needs an exact `str` prefix; `missing_pins` and `item701_tokens_sha256` refuse more than
  `65,536` characters before any split; `simulate_pack_matrix` refuses a non-writable `--fs-dir` and turns a
  failed private temp dir into `Refused`.
- `I-3` Exact-case directories. `--pack-dir` and `--fs-dir` must be listed in their parent with the given
  spelling (so `PACK_A` for `pack_a` on APFS is refused, `rc 2`); the root directory is refused.
- `I-4` Scanner gaps. The D-5 view reads every ASCII punctuation character as a space, so `no/timers`,
  `no_timers`, `no, timers`, `**no** timers`, `` `no` `timers` ``, `no (timers)` and `no'timers` are
  `BARE_NO_TIMERS`. `MP4_READY_CLAIM` flags `mp4 ready` / `mp4ready` in any case, dash, NFKC or punctuation form in
  the writeup, the JSON manifest strings and the Markdown manifest; `MANIFEST_MD_HOLD_MISSING` unless the Markdown
  manifest states `MP4_HOLD_PENDING_KOKORO`. Manifest scans include every dict key that is not a canonical key
  name. `WRITEUP_OUTSIDE_MARKERS` for any non-whitespace text outside the delta block markers.
- `N-1` `WRITEUP_ITEM701_TOKENS` unless the whitespace-collapsed body with the D-5 fix reverted hashes to the
  Item 701 pin (a silent word edit fails). `MANIFEST_KEYS` for other top-level keys; `MANIFEST_FIELD: <key>` for
  `identity`, `judge_kit`, `live_page`, `shelter_zip`, `video`, `writeup` (all but its SHA-256, which
  `MANIFEST_WRITEUP_SHA` checks against the writeup bytes), `train_id_firewall`, `repro` and `owner_steps`;
  `MANIFEST_N3` unless cue 33 keeps its pinned record.
- `N-2` `--train-csv` must be listed with its exact spelling (`TRAIN.CSV` for `train.csv` is refused).
- `N-3` `item701_tokens_sha256` refuses more than `65,536` characters.

New finding codes: `WRITEUP_OUTSIDE_MARKERS`, `WRITEUP_ITEM701_TOKENS`, `MP4_READY_CLAIM`,
`MANIFEST_MP4_READY_CLAIM`, `MANIFEST_MD_MP4_READY_CLAIM`, `MANIFEST_MD_HOLD_MISSING`, `MANIFEST_KEYS`,
`MANIFEST_N3`, and `MANIFEST_FIELD` for the fields above. `simulate-pack-matrix` adds 27 `d1_*` rows (10 D-5
punctuation forms, `MP4_READY` in the writeup and both manifests, text outside the markers, a word edit, JSON-key
smuggling, manifest field edits, a missing hold status, and refusals for a wrong-case pack dir, a wrong-case,
root or read-only `--fs-dir` and the root pack dir). The tests add `Delta1Tests` (one or more tests per finding).

## Delta-2 hardening (Item 734 Delta-1 blind re-review)

The Delta-1 blind re-review (`0B / 2I / 3N`) found no blocker; Delta-2 closes all 5 findings without weakening a
check. The canonical pack bytes are unchanged (the same 4 pins as above).

- `D1-I-1` Bounded manifest shapes. `manifest_md` (through `_same_shape`) raises `PackError` for an `int` longer
  than `MAX_INT_BITS` (`1,024`) bits (`10**5000` cannot be formatted on Python 3.11+), more than `JSON_MAX_NODES`
  (`20,000`) walked nodes, or more than `65,536` string characters in total, like the frozen kit's
  `_check_pack_shape`.
- `D1-I-2` One claim view per scanned text. `_claim_view` is bit-identical to the frozen `claim_view` (unit-tested
  on ASCII, Latin-1, CJK, Cyrillic, emoji, combining marks, zero-width and fullwidth characters, `U+00DF`, the
  `U+FDFA` expansion, Hangul jamo and chunk boundaries) but applies the claim table once and runs the frozen
  chunked NFKC only when `unicodedata.is_normalized` says the mark-free text is not NFKC; the second table pass
  runs only when NFKC changed the text. `_writeup_findings` computes the body view once and runs the frozen kit's
  writeup checks on it (the same steps and findings as `check_writeup_text`) plus the pin, D-5, video and
  `MP4_READY` scans. `verify_blobs` hands that view, joined with the views of the text around the ASCII markers,
  and the Markdown manifest's copy-scan view to the train-ID scan, so the writeup and the Markdown manifest cost
  one NFKC pass each (the JSON manifest's copy scan reads its decoded strings, a different text from the file
  bytes that the ID scan reads, so it has one view per text). Exact fast paths keep the frozen results:
  Latin-1 strings are translated with an equal 256-byte table, the punctuation view replaces only the characters
  present, literal pre-checks skip a frozen pattern that cannot match (no ASCII digit, `://`, `.`, `@`, `0` or
  lookahead letter), an NFKC view equal to the casefolded text reuses the casefolded ID count, the train-ID table
  check and prefix filter run as C-level set passes, and sparse ID-candidate starts are found with `str.find`.
  `redos-bench` adds the 7 probes of the review: `p01_writeup_cjk_65536c`, `p03_writeup_emoji_65536c`,
  `p04_vb_writeup_latin1_65536b`, `p10_vb_2files_latin1_120kb`, `r07_vb_all3_latin1_180kb`,
  `r08_vb_all3_cjk_195kb` and `p09_vb_all3_latin1_65536bx3` (three `65,536 B` Latin-1 files).
- `D1-N-1` The D-5 and `MP4_READY` view also reads `U+2018`, `U+2019`, `U+201C`, `U+201D`, `U+00B7`, `U+2022`,
  `U+2044`, `U+2215`, `U+3001`, `U+3002`, `U+00AB`, `U+00BB`, `U+201A`, `U+201E`, `U+2039` and `U+203A` as a
  space (NFKC keeps them), so all 14 typographic forms of the review are caught.
- `D1-N-2` `build_manifest` wraps every frozen-kit call on the body, so a `U+FDFA` expansion past the view cap is a
  `PackError`, never a leaked `KitError`.
- `D1-N-3` Exact case on every ancestor. `--pack-dir`, `--fs-dir` and `--train-csv` must list every path component
  in its parent with the given spelling (`<tmp>/SUB_DIR/pack_a` for `<tmp>/sub_dir/pack_a` on APFS is refused,
  `rc 2`); an ancestor that cannot be listed is refused.

`simulate-pack-matrix` adds 20 `d2_*` rows (10 typographic D-5 forms, 4 typographic `MP4_READY` forms, and a
wrong-case ancestor for the pack dir, `--fs-dir` and `--train-csv`, with the exact spelling still passing). The
tests add `Delta2Tests`.
