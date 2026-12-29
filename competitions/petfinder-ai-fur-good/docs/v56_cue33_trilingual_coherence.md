# v5.6 cue-33 patch plan and trilingual coherence (Item 744)

`scripts/v56_cue33_trilingual_coherence.py` is a stdlib-only, offline, text-only helper with two jobs.

1. **Cue 33 (Item 709 finding `N-3`).** In the frozen demo pack (`SHA256SUMS` `aa2e6424b81c`), cue 33 of
   `v56_demo.en.srt` is the single word "runs." and shows for `313 ms` (`168,687..169,000 ms`, shot `S12`). The
   tool reproduces that margin from the pack (read only, every `SHA256SUMS` line checked), computes a
   deterministic re-wrap and re-time plan for cues 32/33, validates it, and can write the plan plus a patched
   SRT into an empty directory. The patch is input for the Kokoro re-render only. The frozen pack is never
   written, no MP4 exists, and the video stays `MP4_HOLD_PENDING_KOKORO` (QA verdict `V56_PACK_HOLD_NO_MP4`,
   `KOKORO_MISSING_FAIL_CLOSED`).
2. **Trilingual coherence.** Cross-checks EN/BM/ZH copy, pinned metrics and honesty labels across `web/v56`,
   the offline shelter ZIP (`103,183 B`, `42522554dc85`) and the canonical Item 734 writeup pack, with a
   train-ID firewall over every surface.

No network, no subprocess, no ffmpeg, no TTS, no downloads, no GPU, no regular expressions, no dynamic code.
Python 3.9 grammar; tested on Python 3.9, 3.12 and 3.13.

## The cue-33 plan

| Cue | Before (ms) | After (ms) | Last words before | Last words after |
|---|---|---|---|---|
| 32 | `163,500..168,687` (`5,187`) | `163,500..168,000` (`4,500`, `16.9` cps) | "none until a pilot" | "none until" |
| 33 | `168,687..169,000` (`313`) | `168,000..169,000` (`1,000`, `13.0` cps) | "runs." | "a pilot runs." |

Rule (fixed constants, no tuning): move the fewest trailing words of cue 32 into cue 33 so that cue 33 has at
least 3 words (this also closes the orphan-word split the Item 734 manifest records); greedy-wrap both cues
into at most 2 lines of at most 42 characters; put the 32/33 boundary `1,000 ms` before the end of cue 33,
stepping down by `100 ms` to the `500 ms` floor until cue 32 reads at no more than `20` characters per second.
Only these two cues change: cue 32 keeps its start, cue 33 keeps its end, the other 33 cues and the total
(`174,500 ms`, cap `175,000 ms`) are unchanged, the word sequence is unchanged, every timestamp is strictly
increasing and no cues overlap. The patched SRT is `3,349 B`, SHA-256 prefix `a01fc4988035`.

## Commands

Run from `competitions/petfinder-ai-fur-good` with
`python3 -I -B -W error scripts/v56_cue33_trilingual_coherence.py <cmd>`. There is no `--help`. Paths must be
absolute and normalised (no `.`, `..`, `//`, trailing `/`), ASCII without control characters, exact case in
every component and free of symlinks (on macOS use `/private/tmp`, not `/tmp`). Exit codes: `0` GO, `1` HOLD
(JSON report on stdout), `2` refused (stdout empty, one `error:` line on stderr).

| Command | Arguments | GO status |
|---|---|---|
| `verify-cue33-plan` | `--pack-dir <demo pack>` | `CUE33_PLAN_GO` |
| `emit-cue33-patch` | `--pack-dir <demo pack> --out-dir <empty dir> [--train-csv <file>]` | `CUE33_PATCH_GO` |
| `check-trilingual-pack` | `--web-dir <d> --zip-path <zip> --writeup-dir <d> --train-csv <file>` | `TRILINGUAL_GO` |
| `simulate-coherence-matrix` | `[--fs-dir <empty dir>]` | `COHERENCE_MATRIX_GO` |
| `redos-bench` | none | `REDOS_OK` |

### verify-cue33-plan

The pack dir must list exactly `SHA256SUMS`, `v56_contact_sheet.png`, `v56_demo.en.srt` and
`v56_render_qa.json` (exact case). Files are opened with `O_NOFOLLOW` and size-capped. Findings:
`PACK_FILE_SET`, `PACK_SUMS_PIN` (the `SHA256SUMS` file itself must hash to the frozen `aa2e6424b81c...`),
`PACK_SUMS_FORMAT`, `PACK_SUMS_SET`, `PACK_SUMS_MISMATCH`; `SRT_FORMAT` (strict ASCII LF SRT: sequential indexes,
`HH:MM:SS,mmm --> HH:MM:SS,mmm`, 1-2 lines of 1-42 characters, no double spaces, one final LF),
`SRT_ORDER`, `SRT_OVERLAP`, `SRT_DURATION`, `SRT_CUE_COUNT`, `CUE33_BEFORE_DRIFT` (cue 33 must still be the
frozen `313 ms`); `QA_MALFORMED` (duplicate keys, NaN, depth over 64, integers over 64 digits), `QA_SCHEMA`,
`QA_SRT_SHA`, `QA_PNG_SHA`, `QA_CUE_COUNT`, `QA_DURATION`, `QA_MP4_HOLD` (verdict, `mp4`, `render`, Kokoro
status and the `mp4` check must all still say "not rendered"), `QA_LABELS`, `QA_SHOTS`; the plan's own
`PLAN_*` and `PATCH_*` checks (`PATCH_MARGIN`, `PATCH_OVERLAP`, `PATCH_ORDER`, `PATCH_DURATION`, `PATCH_WORDS`,
`PATCH_SCOPE`, `PATCH_CPS`, `PATCH_WRAP`, `PATCH_ROUNDTRIP`, `PLAN_INFEASIBLE`, `PLAN_MP4_HOLD`).

### emit-cue33-patch

Runs the same checks, then writes `cue33_patch_plan.json`, `v56_demo_cue33_patched.en.srt` and `SHA256SUMS`
(sorted by name, `<sha256>  <name>` lines, ASCII, LF, no blank lines) with `O_EXCL | O_NOFOLLOW`, mode `0644`.
`--out-dir` must exist, be empty, have no symlink or wrong-case component and lie outside every git checkout.
With `--train-csv` the three files are scanned for train IDs first. On any finding nothing is written. Two
runs give identical bytes (plan `37e43b9523a4`, patched SRT `a01fc4988035`).

### check-trilingual-pack

- `web/v56`: exactly the 7 page files, each pinned (bytes and SHA-256 prefix, as in the Item 734 manifest).
  The `I18N` block of `core.js` (between `/*I18N-BEGIN*/` and `/*I18N-END*/`) is parsed as strict JSON:
  locales exactly `en`/`ms`/`zh` (`I18N_LOCALES`); the same 80 keys (`I18N_KEYS`); per key the same number
  tokens such as `1080 x 1350` or `1,000` (`I18N_METRIC_DRIFT`) and the same `{placeholders}`
  (`I18N_PLACEHOLDER`); every key labelled `[simulated]` in English keeps a simulated label (`[simulasi]`,
  `[\u6a21\u62df]` or the English tag) and no other key gains one (`I18N_SIM_TAG`); BM and ZH `review_status`
  carry `NEEDS_NATIVE_REVIEW` and English does not (`I18N_NATIVE_REVIEW`); every `status_unmeasured` carries
  `UNMEASURED_PENDING_PILOT` (`I18N_UNMEASURED`); the 4 opt-in stopwatch keys exist (`I18N_STOPWATCH`). The two
  BM/ZH keys that keep the English tag verbatim (`sens_h`, `sens_note`, Item 730 `D-7`) are reported as facts.
- ZIP: pinned size and SHA-256 (`ZIP_PIN`); exactly the 9 `petfinder-v56-offline/` entries (`ZIP_ENTRIES`);
  the inner `SHA256SUMS` matches (`ZIP_SUMS_*`); every web entry is byte-identical to `web/v56`
  (`ZIP_WEB_DRIFT`); unreadable archives are `ZIP_MALFORMED`.
- Writeup pack (exactly 4 files): each file equals the canonical Item 734 bytes (`WRITEUP_NOT_CANONICAL`); the
  pack seal holds (`WRITEUP_SUMS_*`); the delta is at most `1,500` words (`WRITEUP_WORDS`); the 4 honesty labels
  appear (`WRITEUP_LABEL`); every metric token recomputed from the inputs appears verbatim (`WRITEUP_METRIC`:
  first-load and full-page bytes summed from `web/v56`, ZIP bytes, SHA-256 prefix and unpacked bytes, model
  bytes, the train-ID count, plus the fixed caps, `14 of 14`, `connect-src 'none'`, `SIM-0001`, `SIM-0003`);
  the `D-5` opt-in stopwatch sentence is present and the bare two-word phrase is absent in any case, dash,
  NFKC or whitespace form (`WRITEUP_D5`); no attributed testimonial (`WRITEUP_TESTIMONIAL`) and no video link
  (`WRITEUP_MP4_LINK`). The JSON manifest must keep `MP4_HOLD_PENDING_KOKORO` with `video_link: null`
  (`MANIFEST_MP4_HOLD`), the cue-33 record `168,687..169,000 N3_OPEN_DEFERRED` (`MANIFEST_N3`), and ZIP, page
  and firewall facts equal to the recomputed ones (`MANIFEST_ZIP`, `MANIFEST_WEB`, `MANIFEST_FIREWALL`).
- Train IDs: `PetID` and `RescuerID` from `train.csv` (`20,588` IDs; sha12 pinned, `TRAIN_CSV_PIN`) are searched
  in every web file, the ZIP README and checksums and the 3 writeup files, in case-sensitive, casefolded and
  NFKC-casefolded views (`TRAIN_ID`; counts only, never the ID). The search samples every fifth position
  against a 5-gram index, so it is linear in the text size.

Generate the canonical writeup pack with the frozen Item 734 tool into a fresh directory first:
`python3 -I -B scripts/v56_writeup_submission_pack.py emit-writeup-pack --out-dir <dir> --train-csv <file>`.

### simulate-coherence-matrix

Runs `113` fixed scenarios on synthetic fixtures (synthetic 35-cue SRT on the frozen S12 grid, synthetic QA,
pages, ZIP and writeup pack, and a synthetic ID table whose IDs start with `zq`/`zr`, which no real ID does):
valid plan and patch, overlap, margin under `500 ms`, total over `175,000 ms`, non-monotonic and zero-length
cues, tampered SRT/QA/`SHA256SUMS`, MP4-hold drift, trilingual metric/placeholder/label drift, `D-5` wording
regressions (plain, full-width, dashed, fix removed), testimonials, video links, manifest drift, train-ID
leaks in all three views, lexical path traps and the CLI refusal matrix. With `--fs-dir` (an empty directory)
8 more scenarios build and remove real traps there (wrong-case and symlink components, non-empty or file
output dir, output dir inside a git checkout, wrong pack file set, directory read as file); the directory is
left empty. The JSON report carries a digest that is identical on every run.

### redos-bench

`35` probes of `64-256 KiB` (SRT parser, strict JSON, Markdown normalisation and scans, number and
placeholder extraction, ID scan and views, `SHA256SUMS`, `I18N` split). Each probe is timed as the median of 3
runs with the garbage collector on and with it off; the larger median must be at most `25 ms`.

## Tests

`python3 -I -B -W error tests/test_v56_cue33_trilingual_coherence.py` (stdlib `unittest`, temp dirs under
`/private/tmp/i744.*`, no output on success).
