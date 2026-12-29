# v5.6 judge kit (Item 722)

`scripts/v56_judge_kit.py` is a stdlib-only, offline, text-only helper for the last steps before judging:
a low-memory preflight for the Kokoro re-render of the v5.6 demo video, a gate for the Kaggle writeup, and a
trilingual (English, Bahasa Melayu, Simplified Chinese) share pack for Malaysian shelters. It never touches the
network, never downloads or fabricates model weights, never runs ffmpeg and writes no binary files.

Facts it pins (from the Item 701 publish pack, commit `6cf78f7cd051`): first load `42,704 B` (cap `65,536 B`),
full page `302,448 B` (cap `327,680 B`), offline shelter ZIP `petfinder-v56-offline.zip` `103,183 B`, SHA-256
`42522554dc85`, live page `https://luohu-arch.github.io/petfinder-ai-fur-good/v56/`.

## Commands

Run from `competitions/petfinder-ai-fur-good` with `python3 -I -B scripts/v56_judge_kit.py <command>`.
Every path must be absolute, normalised (no `.`, `..`, `//` or trailing `/`), free of control characters and
of symlinks in any component (on macOS use `/private/tmp`, not `/tmp`). Exit codes: `0` pass, `1` a check
failed (JSON report on stdout), `2` refused (bad command line, unsafe path or unreadable input; stdout empty,
one `error:` line on stderr).

| Command | Arguments | Pass condition |
|---|---|---|
| `verify-kokoro-plan` | `--pack-dir <dir> [--kokoro-model-dir <dir>]` | `RERENDER_GO` or `RERENDER_GO_FIX_N3` |
| `check-writeup` | `--writeup <file> [--train-csv <file>]` | `WRITEUP_GO` |
| `emit-share-pack` | `--out-dir <dir> [--train-csv <file>]` | `SHARE_PACK_GO` |
| `simulate-kit-matrix` | none | `MATRIX_GO`, same digest on every run |
| `redos-bench` | none | `REDOS_OK`: every probe median `<= 25 ms` |

### verify-kokoro-plan

1. Demo pack: `SHA256SUMS` must list exactly `v56_contact_sheet.png`, `v56_demo.en.srt` and
   `v56_render_qa.json`; each file is opened with `O_NOFOLLOW`, size-capped and hashed in `<= 4 MiB` chunks.
   `v56_render_qa.json` is parsed strictly (no NaN/Infinity, no duplicate keys, numbers `<= 32` characters,
   depth `<= 32`, `<= 20,000` nodes). The pack dir and its 4 files must be listed with their exact names, so a
   case-insensitive volume cannot pass `V56_DEMO.EN.SRT` for `v56_demo.en.srt`.
2. SRT rules: LF only, `<= 512` cues, increasing index, positive non-overlapping timestamps, non-empty text,
   `<= 2` lines of `<= 42` characters, `<= 20` characters per second, `>= 1,000 ms` per cue, no timing claims.
   A one-word cue that continues an unfinished sentence of the previous cue is reported as
   `SRT_ORPHAN_WORD_SPLIT`; cue text whose normalised view passes the cap is `SRT_TEXT_UNSCANNABLE`.
   Only the N-3 class (`SRT_FLASH_CUE`, `SRT_ORPHAN_WORD_SPLIT`) may be left for the re-render to fix; any
   other SRT finding is listed in `srt.blocking_codes` and turns a ready plan into `SRT_FINDINGS_HOLD` (rc `1`).
3. Deferred Item 709 finding `N-3`: on the frozen pack (`SHA256SUMS` `aa2e6424b81c`) cue 33
   (`00:02:48,687 --> 00:02:49,000`, text `runs.`) is shown for `313 ms`. The report's `n3` block says
   `N3_OPEN_DEFERRED` with codes `SRT_FLASH_CUE` and `SRT_ORPHAN_WORD_SPLIT`, and turns `N3_CLOSED` once a
   re-render rebalances the S12 caption wrap.
4. Kokoro weights: `kokoro-v1.0.int8.onnx` (`6e742170d309`) and `voices-v1.0.bin` (`bca610b8308e`), pinned as
   in `scripts/v521_render_demo_video.py`. Each must be a regular file (no symlink) of at most
   `500,000,000 B`; size is checked before any read, then the SHA-256 is streamed in `<= 4 MiB` chunks, so
   extra memory is one chunk. Statuses: `KOKORO_READY`, `KOKORO_MISSING` (no dir or files absent),
   `KOKORO_CORRUPT` (hash mismatch), `KOKORO_OVERSIZED`, `KOKORO_UNSAFE` (symlink, directory, unreadable).
   `KOKORO_UNSAFE` wins over every other problem (a symlink next to an absent file is unsafe, not missing).
   A weight counts only when the model dir lists it with its exact name (`VOICES-V1.0.BIN` is absent).
   Verdict order: `PACK_HASH_MISMATCH`, then any non-ready Kokoro status, then `SRT_FINDINGS_HOLD`, then
   `RERENDER_GO_FIX_N3` / `RERENDER_GO`. Anything but the last two exits `1`. Weights are never downloaded or
   generated.

Today the frozen pack has no weights next to it, so the expected result is verdict `KOKORO_MISSING`, rc `1`,
with the `N-3` cue 33 finding as the only SRT anomaly.

### check-writeup

Checks only the block between `<!-- WRITEUP-V56-DELTA-BEGIN -->` and `<!-- WRITEUP-V56-DELTA-END -->` when
both markers are present (once each, in order), else the whole file. The body is capped at `65,536`
characters. Findings:

- `WORD_LIMIT`: more than `1,500` whitespace-separated words.
- `MISSING_LABEL`: any of `NOT_YET_RUN`, `UNMEASURED_PENDING_PILOT`, `NEEDS_NATIVE_REVIEW`, `[simulated]`
  absent as a whole token (`XNOT_YET_RUNX` does not count).
- `MISSING_FACT`: `42,704 B`, `302,448 B`, `103,183 B` or `42522554dc85` absent as a whole token
  (`142,704 B` and `42522554dc85deadbeef` do not count; the full ZIP SHA-256 does).
- `STALE_FACT` (`42,658 B`, `302,402 B`: R0 build values) and `UNKNOWN_BYTE_FIGURE` (any `N B`, `N byte` or
  `N bytes` figure, with any run of whitespace and `-` or none before the unit, that Item 701 does not
  publish in its canonical grouped spelling; `028 B` and `42704 B` are unknown). The whole view is scanned:
  known figures never use up the `64`-match budget, so a stale figure after any number of known ones is found.
- `TIMING_CLAIM`: a number with a time unit or a clock reading, also when hidden behind NFKC forms
  (fullwidth digits, unit ligatures), Unicode dashes or minus signs, zero-width or format characters,
  combining marks or scientific notation, rare dashes (`U+2E3A`, `U+2E3B`, `U+2043`, `U+1806`, `U+058A`),
  blank fillers (`U+3164`, `U+2800`), spacing marks (`U+0903`), ratio colons (`U+2236`), 3-digit clocks
  (`120:00`) and spelled-out numbers (`three seconds`, `a few ms`; whitespace runs are collapsed first, so
  `half  a minute` also counts).
- `TESTIMONIAL`: endorsement markers (`told us`, `said the`, `5 stars`, `game-changer`, ...) or a quote that
  opens with a first-person word; whitespace runs (Markdown line wraps, double spaces) are collapsed first.
- `SHELTER_COUNT`: digit or number-word (`two` to `ninety`, `dozens of`, ...) counts of shelters, rescues,
  adoptions, volunteers, users, ...; any whitespace or `-` may separate number and noun.
- `URL`: any URL other than the live page (userinfo, tracking parameters, other hosts, bare `www.`), also when
  glued to CJK text or to a preceding word (`xhttps://`). Every URL is counted, so any number of copies of
  the live page is fine; only the list of bad URLs stops at `64`.
- `PII`: emails and Malaysian-style phone numbers, in the raw text and in the claim view (zero-width
  characters, fullwidth `@` and Unicode dashes do not hide them). With `--train-csv`, `TRAIN_ID` for any of the
  `20,588` train IDs (case-sensitive, casefolded, NFKC-casefolded). ASCII text of up to `262,144`
  characters takes one prefix-filtered pass (about `17 ms` for `128 KiB` on CPython 3.9); non-ASCII text is
  capped at `65,536` characters and its NFKC view is built exactly like the claim view.

The claim view is built with one `str.translate` pass (marks, fillers and zero-width characters deleted,
dashes mapped to `-`), an NFKC pass on mark-free text in `4,096`-character chunks that stops with a refusal
as soon as the output passes `65,536` characters, the body cap (`U+FDFA` alone expands to 18 characters, so
`3,641` of them are refused), and a second
`str.translate` pass, so it is linear on CPython 3.9 to 3.13. Each scanner reports at most `64` matches.

### emit-share-pack

Writes `v56_share_pack.json` (ASCII, Chinese as `\uXXXX`), `v56_share_pack.md` (UTF-8) and `SHA256SUMS` into
a new or empty directory. Per language: poster title, poster body, poster facts line, WhatsApp message and
Instagram caption. Bahasa Melayu and Chinese entries carry `NEEDS_NATIVE_REVIEW`; demo listings are
`[simulated]`; shelter results are `UNMEASURED_PENDING_PILOT`. The only URL is the live page. Before writing,
the pack is checked for language and field parity, the ZIP and page facts, labels, timing claims,
testimonials, shelter counts, URLs, PII and (with `--train-csv`) train IDs; the top-level schema, kind,
source commit, live URL, ZIP and page values must equal the pinned ones exactly (dicts with mixed-type keys
are a finding, not an error) and the notes are scanned like the copy. Each language entry must have exactly
the keys `language`, `labels` and the 5 copy fields, its `language` must be the pinned name, its labels must be
distinct entries of the 4 honesty labels, and `[simulated]` must be a whole token in the WhatsApp and Instagram
copy. Integers in a pack must stay below `1,024` bits. Any finding gives
`SHARE_PACK_HOLD` and nothing is written. The out dir is refused (`rc 2`) when it is relative, contains a
symlink, is not empty, is not writable, or lies inside a git checkout or worktree (a `.git` file or
directory in it or any parent). Files are created with `O_EXCL | O_NOFOLLOW`. Output bytes are identical on
every run.

### simulate-kit-matrix and redos-bench

The matrix runs fixed fixtures through every check: Kokoro absent, empty, corrupt, oversized (sparse file),
one file missing, symlinked, directories, fixture pins ready, tiny cap; cue 33 present, rebalanced,
non-monotonic, empty, long line, three lines, high CPS, timing claim, zero duration; writeup baseline,
`> 1,500` words, each missing label, stale and unknown byte figures, 14 obfuscated timing claims, 4
testimonials, 4 shelter counts, 3 URLs, an email; share-pack parity and 6 mutations; and the Delta-1 cases (a
symlink next to an absent weight, 20 scanner bypasses from the R0 review, token-bounded facts and labels, NFKC
expansion, duplicate JSON keys, a CJK-glued URL, 3 metadata mutations, a dict subclass) and the Delta-2 cases
(byte figures after 64 known ones in a writeup and in the notes, hyphenated units, collapsed spelled-out
timings, 65 live URLs, an under-cap NFKC refusal, mixed-type keys, a 5,000-digit int, 4 language-entry
mutations). Fixtures live in a
private temp dir (prefix `i722.`) removed at the end. The digest covers every case result and is identical
across runs.

`redos-bench` times `>= 24` adversarial inputs of 64 to 256 KiB (3 runs with the garbage collector on and 3
with it off; the larger median must be `<= 25 ms`): timing
floods (plus, dash, digit, dot, exponent, clock), combining-mark and zero-width floods, fullwidth and CJK NFKC
floods, testimonial, count, byte-figure, URL userinfo, scheme, email, label and phone near-misses, SRT cue
and timestamp floods, JSON nesting, unclosed string, escaped quote, digit, exponent, width and duplicate-key
floods, the Delta-1 NFKC expansion (`U+FDFA`, `U+2493`, `U+FB03`) and dense-claim probes, and the Delta-2
probes (`U+FDFA` with dense mixed ASCII claims under and over the view cap, 64+ known byte figures, 1,149 live
URLs, `id_hits` on `64 KiB` and `128 KiB` ASCII with a synthetic 20,588-ID table).
Inputs above a cap are rejected before any scan.

## Tests

    python3 -I -B -m unittest discover -s tests -p 'test_v56_judge_kit.py'

The tests write nothing to stdout and remove their temp dirs. They need no network, no weights and no
`train.csv`.
