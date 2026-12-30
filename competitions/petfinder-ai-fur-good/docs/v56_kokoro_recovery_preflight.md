# v5.6 Kokoro-82M offline recovery and cue-33 re-render preflight (Item 751)

`scripts/v56_kokoro_recovery_preflight.py` answers one question without rendering anything: could the Kokoro
re-render of the v5.6 demo video start now, and if not, why not? It is stdlib-only, offline and text-only: no
network, no subprocess, no ffmpeg, no TTS inference, no downloads, no regular expressions, no dynamic code.
Python 3.9 grammar; tested on Python 3.9.6, 3.12.14 and 3.13.18.

While the pinned weights are absent or invalid the video stays `MP4_HOLD_PENDING_KOKORO`. Even when every input
checks out the tool only reports `RERENDER_INPUTS_READY` with video `MP4_NOT_RENDERED_OWNER_RENDER_PENDING`: the
owner still renders in an owner venv, listens once end to end and gets a cross-model blind review. The online
v5.2.2 weights are never read or touched (`ONLINE_V522_WEIGHTS_FROZEN_UNTOUCHED`).

## Pins

| What | Value | Source |
|---|---|---|
| ONNX model | `kokoro-v1.0.int8.onnx`, SHA-256 `6e742170d309...`, cap `100,000,000 B` | v5.2.1 `KOKORO_FILES` |
| Voices | `voices-v1.0.bin`, SHA-256 `bca610b8308e...`, cap `45,000,000 B` | v5.2.1 `KOKORO_FILES` |
| Config | `config.json`, SHA-256 `5abb01e2403b...`, cap `65,536 B` | v5.2.1 `KOKORO_FILES` |
| Voice | `am_michael` | `docs/v56_demo_video_runbook.md` |
| Cue 33 | `313 -> 1,000 ms`, `35` cues, `174,500 ms` (cap `175,000 ms`; spec bound `180,000 ms`) | Item 744 |
| Plan / patched SRT | SHA-256 `37e43b9523a4...` / `a01fc4988035...` | Item 744 `emit-cue33-patch` |

File sizes are capped, not pinned; the SHA-256 decides. The caps sum to under `150,000,000 B` (`< 150 MB`), and
hashing streams `4 MiB` chunks, so the probe never holds a weight file in memory. Every run re-reads the frozen
runbook, the cue-33 doc and the v5.2.1 renderer and reports `DOC_DRIFT` if any pinned name, hash, voice or cue-33
constant is no longer there.

The direct Python API (`doc_findings()`, `diagnose()`, `readiness()`) accepts an optional `read_doc` hook. It must
be `None` (read the real files) or callable; any other value, including falsy ones such as `False`, `""`, `0` and
`[]`, raises `Refusal` before any probe. The hook fails closed: if it raises any exception, or returns anything but
exact `bytes` of at most `1,048,576 B` (`bytes` subclasses, `bytearray`, `memoryview`, `str`, `None`, `int`, over-cap
bytes), or bytes that are not UTF-8, that document is reported as `DOC_DRIFT` `"unreadable"`; it never crashes and
never passes.

## Commands

Run from `competitions/petfinder-ai-fur-good` with `python3 -I -B -W error scripts/v56_kokoro_recovery_preflight.py
<cmd>`. There is no `--help` (`--help`/`-h` are refused). Exit codes: `0` GO, `1` HOLD (canonical sorted-key
single-line JSON on stdout), `2` refused (stdout empty, one ASCII `error:` line on stderr). Paths must be
absolute, printable ASCII, normalised (no `.`, `..`, `//`, trailing `/`) and at most `1,024` characters.
`--plan`, `--srt`, `--expected-sums` and `--fs-dir` must also match the exact case of every component in its
parent's listing: on case-insensitive APFS a wrong-case path (for example `SUMS.JSON` for `sums.json`, or a
wrong-case `--fs-dir`) is refused with exit `2` and never falls through to a probe or a `RECOVERY_MATRIX_HOLD`.
Input files are read in a loop until end of file or one byte past the cap.

| Command | Arguments | GO status |
|---|---|---|
| `diagnose-kokoro-dir` | `--model-dir <dir> [--expected-sums <json>]` | `KOKORO_WEIGHTS_VERIFIED` |
| `verify-rerender-readiness` | `--model-dir <dir> --plan <plan json> --srt <patched srt>` | `RERENDER_INPUTS_READY` |
| `simulate-recovery-matrix` | `[--fs-dir <empty dir>]` | `RECOVERY_MATRIX_GO` |
| `redos-bench` | none | `REDOS_OK` |

### diagnose-kokoro-dir

Walks every component of `--model-dir` with `lstat` (no symlink anywhere, every component a directory, exact
case checked against the parent listing), opens the directory with `O_NOFOLLOW | O_NONBLOCK | O_DIRECTORY`,
checks the open handle is the same directory, lists at most `4,096` entries and probes each pinned file relative
to that handle: `lstat` must be `S_ISREG` with `st_nlink == 1` and within the cap; the file is opened with
`O_NOFOLLOW | O_NONBLOCK` (a FIFO never blocks), re-checked with `fstat` (same inode) and hashed in `4 MiB`
chunks; a size change while reading is reported. Permission errors are reported, never raised: a pinned name
that is listed but cannot be `lstat`ed (for example a mode `0o444` directory, readable but not searchable) is
`FILE_UNREADABLE`, and only `FileNotFoundError` is `FILE_MISSING`. The direct Python API `probe_model_dir()`
applies the same lexical `--model-dir` rules first and raises `Refusal` on `None`, empty, `/`, relative, `str`
subclass or control-character paths.

Root-cause verdict (first match wins):

1. `HOLD_KOKORO_WEIGHTS_MISSING`: `MODEL_DIR_MISSING`, `FILE_MISSING`, `FILE_WRONG_CASE`.
2. `HOLD_KOKORO_UNREADABLE`: `MODEL_DIR_SYMLINK`, `MODEL_DIR_NOT_A_DIRECTORY`, `MODEL_DIR_UNREADABLE`,
   `MODEL_DIR_WRONG_CASE`, `MODEL_DIR_TOO_MANY_ENTRIES`, `MODEL_DIR_RACE`, `FILE_SYMLINK`, `FILE_NOT_REGULAR`,
   `FILE_HARDLINK`, `FILE_OVERSIZE`, `FILE_UNREADABLE`, `FILE_RACE`, `FILE_SIZE_CHANGED`, `WEIGHTS_OVER_BUDGET`.
3. `HOLD_KOKORO_HASH_MISMATCH`: `FILE_HASH_MISMATCH`.
4. `KOKORO_WEIGHTS_VERIFIED`: all three files match.

If the weights verify but the frozen docs drifted (`doc_findings` non-empty) the status is `HOLD_DOC_DRIFT`,
matching exit `1` and `render_eligible: false`.

Extra directory entries are listed (escaped, at most 32) under `unexpected`. The report carries deterministic
recovery steps for the causes found: an owner action outside this tool fetches the files once from the sources in
`docs/v521_render_qa_runbook.md`; the steps name each file, its cap and its full SHA-256 and say to re-run the
diagnosis. Nothing is downloaded and no other voice is substituted.

`--expected-sums` (strict JSON, at most `4 KiB`, exactly the three file names, 64 lowercase hex each) replaces
the pins for the probe only; the report then says `"pins": "EXPECTED_SUMS_CUSTOM"` and `render_eligible: false`.
Only the frozen pins can make `render_eligible` true.

### verify-rerender-readiness

Uses the frozen pins only: the Python API `readiness()` refuses (`Refusal`) any `pins` other than the frozen tuple
and any `plan_data`/`srt_data` that is not exact `bytes` (checked before hashing), so it can never report
`RERENDER_INPUTS_READY` on stub weights. A `pins` value other than the frozen object itself is accepted only if it
is an exact `tuple` of three exact 3-`tuple`s whose elements are exact `str`, `str`, `int`; that structure is
checked before any `==`, so a caller-defined `__eq__` (always-true or raising) never runs, and `tuple`, `str` or
`int` subclasses are refused. An exact-type equal clone is accepted and behaves like the frozen pins.
`readiness_synthetic()` is the synthetic-stub variant used only by the
matrix; it applies the same `--model-dir` and `bytes` checks. Inputs `--plan` (`64 KiB` cap) and `--srt` (`64 KiB`
cap) must be regular files with one link, no symlink component and the exact case of every path component (refused
otherwise). Findings (any finding is `RERENDER_HOLD_CUE33_CONTRACT`): `PLAN_PIN`, `SRT_PIN`, `PLAN_MALFORMED`,
`PLAN_SCHEMA`, `PLAN_CUE33` (`before_ms` exactly `313`, `after_ms` exactly `1000`, exact `int`, `bool` never
passes), `PLAN_MARGIN`, `PLAN_CUE_COUNT`, `PLAN_DURATION`, `PLAN_MP4_HOLD` (`MP4_HOLD_PENDING_KOKORO` with an
explicit `video_link: null`), `PLAN_SOURCE` (pack `aa2e6424b81c`), `PLAN_SRT_SHA` (every checked string field must
be an exact `str`, and every dict walked must have exact `str` keys, so a direct API call with a `str`-subclass key
is a finding, not a pass); `SRT_FORMAT` (strict ASCII LF SRT, sequential indexes, 1-2 lines
of 1-42 characters), `SRT_ORDER`, `SRT_OVERLAP`, `SRT_CUE_COUNT`, `SRT_DURATION`, `CUE33_NOT_PATCHED` (cue 32
`163,500..168,000`, cue 33 `168,000..169,000`), `CUE33_MARGIN` (at least `500 ms`), `CUE33_ORPHAN` (at least 3
words); `DOC_DRIFT`. Without findings, any Kokoro verdict other than `KOKORO_WEIGHTS_VERIFIED` gives
`RERENDER_HOLD_PENDING_KOKORO`. Both HOLDs keep `MP4_HOLD_PENDING_KOKORO`. The report also carries the memory guard
(`weights_bytes <= 150,000,000`, `4 MiB` read chunk).

### simulate-recovery-matrix

`129` fixed scenarios without a filesystem (synthetic 35-cue SRT and plan: cue-33 margin, duration and count drift,
orphan word, SRT framing; plan drift incl. `bool`/`float` as `int`, MP4 hold and link; strict JSON and tree hygiene;
verdict precedence; recovery determinism; `str`-subclass plan fields and a `str`-subclass plan key; `22` direct-API
refusals (`probe_model_dir`, `readiness_synthetic`, non-`bytes` inputs, stub pins, a raising-`__eq__` pins tuple and
`str`-subclass pins for `readiness`, non-callable `read_doc` for `readiness`, `diagnose` and `doc_findings`); `2`
fail-closed `read_doc` hooks (raising, returning `str`); `6` cumulative string-character budget
cases; `22` CLI refusals; `6` lexical path traps). With `--fs-dir` (an existing, empty, real directory of exact
case) `33` more scenarios build and remove real traps: missing directory, file as directory and as parent, symlinked
directory and parent, wrong-case directory, valid synthetic stubs (and the same stubs against the frozen pins:
mismatch), missing, wrong-name and wrong-case files, corrupted and empty weights, FIFO, hard link, symlinked file,
directory as file, mode `000` file and directory, oversize, a mode `0o444` directory (`FILE_UNREADABLE`), wrong-case
`--expected-sums`, `--plan`, `--srt` and `--fs-dir` (all refused) next to the exact-case controls, `HOLD_DOC_DRIFT`
with injected doc drift, and four readiness rows (`READY` on stubs, `MP4_HOLD_PENDING_KOKORO` kept on missing,
mismatched and cue-33 drift). The directory is left empty (`fs_dir_left_empty`). The digest is identical on every
run and Python version.

### redos-bench

`37` probes, each the median of 3 runs with the garbage collector on and off (the larger counts; wall and CPU):
`64-256 KiB` JSON (ints, deep openers, long strings, escaped surrogates, digit and float floods, duplicate keys,
wide lists, whitespace, over-cap), binary DAGs of depth 17 and 25, a depth-2000 chain, `500,000`-wide lists,
`[10**4299] * 500` and `10**100000`, a `16,000`-key dict, lone surrogates, long SRTs (many cues, one long line,
control and blank floods, over-cap), long paths, the expected-sums parser, canonical dumps, a `256 KiB` doc
search and four shared `64 Ki`-character string trees (`16,382` CJK or ASCII list entries, a `2,000`-key dict,
a depth-12 binary DAG) that the character budget rejects early. Every probe must be at most `25.0 ms`.

## Hygiene

Strict JSON: duplicate keys, `NaN`/`Infinity`, non-finite floats such as `-1e1000`, number literals over 64
digits (`parse_int` sees the string first), invalid UTF-8 and parser recursion are malformed. Every value then
passes an iterative post-order validator: exact types (`bool` is not an `int`, no `str`/`dict`/`list`/`int`
subclass), string keys, no lone surrogates, `|int| <= 10**64 - 1` (O(1) `bit_length()` short-circuit), finite
floats, depth `<= 64`, no cycles, a width guard that refuses any container of `16,384` or more children or a
running edge total of `16,384` before the first child is visited, fewer than `16,384` expanded nodes and at most
`262,144` expanded string characters across dict keys and string values (both memoised per container as
`(nodes, chars)`, so shared DAGs count as their expansion and cannot amplify a short input into gigabytes of
output). Each string is charged against that budget before its lone-surrogate check, and ASCII strings skip the
UTF-8 encode. The same validator runs before every JSON output.

## Tests

`python3 -I -B -W error tests/test_v56_kokoro_recovery_preflight.py` (55 stdlib `unittest` tests, 13 of them in
`Delta1Tests` and 6 in `Delta2Tests`, temp dirs under `/private/tmp/i751.*`, no stdout).
