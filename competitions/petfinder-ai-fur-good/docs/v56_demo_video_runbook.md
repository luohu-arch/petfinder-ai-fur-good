# v5.6 K1-K2-K3 demo video runbook (offline, academic entry)

Script: `scripts/v56_render_demo_video.py`. Tests: `tests/test_v56_render_demo_video.py`. Storyboard source: the
Item 701 publish pack, section 3 (13 shots, v5.1 -> v5.6). Every on-screen number comes from that pack; nothing
is measured on a phone.

Hard rules: 0 GPU, USD 0, 0 network, 0 browser, 0 uploads (no YouTube, no Kaggle), 0 PII. Never commit media
(`.mp4`, `.png`, `.wav`) into git. Outputs go to an absolute directory outside every git checkout.

## 1. What the renderer does

- 13 contiguous shots, `0:00` to `2:54.5` (`174.5 s`, hard cap `175.0 s`), 1920x1080, 30 fps.
- Slides and burned captions are drawn by Pillow (never ffmpeg text filters). Captions are at most 2 lines of
  at most 42 characters; the sidecar SRT has the same cues.
- Voice: the frozen v5.2.1 pipeline, imported from `scripts/v521_render_demo_video.py` (not copied):
  Kokoro-82M v1.0 int8 (Apache-2.0), voice `am_michael`, pinned SHA-256 weights
  (`kokoro-v1.0.int8.onnx` `6e742170d309...`, `voices-v1.0.bin` `bca610b8308e...`, plus `config.json`), raw
  `onnxruntime` CPUExecutionProvider with 1 thread, misaki G2P (fallback=None) on a digit-free spoken form,
  `torch` never loaded, GPL front ends refused. Per shot the slowest Kokoro speed that fits is used.
- Audio: 48 kHz stereo, three-pass loudness to -16.0 LUFS, true peak <= -1.5 dBTP (v5.2.1 code).
- Video: H.264 High yuv420p crf 20, `-threads 2`, AAC-LC 48 kHz stereo, `+faststart`, stripped metadata.
- QA: ffprobe stream checks, duration <= 175.0 s, faststart, ebur128, clipping, silencedetect (no run >= 5 s),
  blackdetect, MP4 tag and moov leak scan, optional offline ASR round trip (faster-whisper, local files only).

## 2. Fail-closed Kokoro rule

If any pinned model file or any of `numpy`, `onnxruntime`, `misaki`, `num2words` is missing, `pack` still writes
the SRT, the contact sheet, the QA JSON and SHA256SUMS, records `KOKORO_MISSING_FAIL_CLOSED` with the exact
missing file names and packages, writes no MP4, and exits 1 (`V56_PACK_HOLD_NO_MP4` when every other check ran
and passed; `V56_PACK_HOLD` when, for example, `--train-csv` was omitted). It never downloads a model and never
substitutes another voice (no macOS `say`, no robotic TTS).

## 3. Commands

Hygiene on every call: `unset PYTHONWARNINGS; export PYTHONDONTWRITEBYTECODE=1`; run Python with `-I -B`.
One render at a time (16 GB swap guard).

1. Plan check (stdlib only):
   `python3.12 -I -B -W error scripts/v56_render_demo_video.py plan --train-csv <train.csv>`
2. Tests (stdlib only, 0 network, 0 subprocess):
   `python3.12 -I -B -W error tests/test_v56_render_demo_video.py`
3. ReDoS bench (every probe <= 25.0 ms CPU and wall):
   `python3.12 -I -B -W error scripts/v56_render_demo_video.py redos-bench`
4. Pack (offline venv with Pillow; add the Kokoro venv packages and model dir for the MP4):
   `"$T/v/bin/python" -I -B scripts/v56_render_demo_video.py pack --out-dir <abs dir outside git>
   --train-csv <train.csv> --kokoro-model-dir "$T/m" [--asr-python "$T/asr/bin/python" --asr-model-dir "$T/wm"]`
5. Leak scan of any text file (report, notes):
   `python3.12 -I -B scripts/v56_render_demo_video.py scan --file <abs file> --train-csv <train.csv>`

Setting up `$T` (throwaway venvs and model files) is described in `docs/v521_render_qa_runbook.md`; that step
needs the network once and is an owner action, not part of this renderer.

Exit codes: 0 pass (`V56_PACK_GO` only), 1 a check failed, a check did not run, the MP4 was not rendered or the
owner listen is still pending, 2 bad input (stdout empty, one `error:` line). An explicitly empty path flag
(`--train-csv ""`, `--kokoro-model-dir ""`, ...) is bad input, never "not given"; `--kokoro-model-dir` and
`--asr-model-dir` must be existing real directories (a regular file or a symlink is refused).

## 4. Pack contents

| File | When |
|---|---|
| `v56_demo.mp4` | only with local Kokoro assets |
| `v56_demo.en.srt` | always |
| `v56_contact_sheet.png` | always (13 slide tiles, 4x4 grid, first caption burned in) |
| `v56_render_qa.json` | always (verdict, checks, Kokoro status, leak scan, label presence) |
| `SHA256SUMS` | always, written last over every file above |

Verdicts, in this order:

1. `V56_PACK_HOLD`: a check failed, or a check other than `mp4` did not run (for example the train-ID scan when
   `--train-csv` is omitted), or the ASR round trip ran and failed (also on a direct `pack_verdict` call).
2. `V56_PACK_HOLD_NO_MP4`: Kokoro missing (only the `mp4` step did not run), everything else passed.
3. `V56_PACK_GO_PENDING_OWNER_LISTEN`: MP4 rendered and every check passed, but no offline ASR round trip passed
   (`--asr-python` omitted or the helper could not run); same meaning as the v5.2.1
   `UPLOAD_READY_PENDING_OWNER_LISTEN` gate.
4. `V56_PACK_GO`: MP4 rendered, every check passed, train-ID scan run, ASR round trip passed.

The QA JSON records the requested `--voice` under `kokoro.voice` (default `am_michael`) and is written with strict
JSON (no `NaN`/`Infinity`; a non-finite or boolean ffprobe duration counts as -1.0 and fails the duration check).
The contact sheet must end exactly at its PNG `IEND` chunk (no trailing bytes).

## 5. Honesty and privacy locks

- The four labels `NOT_YET_RUN`, `UNMEASURED_PENDING_PILOT`, `NEEDS_NATIVE_REVIEW` and `[simulated]` appear
  verbatim in the script, the SRT, the slides and the QA JSON; the QA records presence per surface.
- No phone timings, stopwatch readings or shelter trial numbers: a timing-claim scan (a number followed by a time
  unit, or a clock reading) must find 0 hits in the script, captions and slides. The scan runs on the
  NFKC-normalised text with zero-width/format characters, combining marks (Mn, Me), every other non-starter
  (combining class > 0) and U+FF9E/U+FF9F removed both before and after NFKC (so `12 s\u0301` is not composed into
  another letter) and Unicode hyphens, dashes and the minus sign (U+2010..U+2015, U+2212) mapped to `-`; it
  accepts any run of spaces, tabs, hyphens or `+` between number and unit (`12  s`, `12-second`,
  `12\u2013second`, `12+ s`), leading decimals (`.5 s`), scientific notation (`1e3 ms`, `1.5E2 s`) and the units
  ms/millisecond(s)/us/microsecond(s)/ns as well as s/min/h and their long forms.
- The airplane-mode shot is a slide labelled `[recorded demo; real-phone check NOT_YET_RUN]`; it is not a
  measurement. Listings are `SIM-0001..SIM-0012 [simulated]`. BM and ZH copy is `NEEDS_NATIVE_REVIEW`.
- Train IDs: all 20,588 PetFinder training identifiers are scanned case-sensitive, casefolded and
  NFKC-casefolded over the script, SRT, slides, PNG text chunks, MP4 tags and moov strings and the QA JSON.
- Path guards: absolute `--out-dir` only, no control characters, no `.`/`..`, no symlinked leaf or parent,
  outside every git checkout, new or empty; outputs are created with `O_EXCL | O_NOFOLLOW`; inputs are read with
  `O_NOFOLLOW` (Kokoro model files too; an unreadable model file is reported as missing, not a crash). ffmpeg
  filter graphs must use only allowlisted filter names (no text, movie or command filters); every filter flag
  form is inspected (`-vf`, `-af`, `-filter`, `-filter:<stream spec>`, `-filter_complex`, `-lavfi`), and options
  that load a file (`-filter_script*`, `-filter_complex_script`, any `-..._script` option, the ffmpeg 7 `-/option`
  form) are refused outright. A filter graph with text after an output label (`scale[out]movie=x.mp4`), an
  unclosed `[` or a nested `[` inside an output label (`scale[a[b]`) is refused.
- Scratch work lives in a private temp dir with prefix `i709.` and is removed on exit. It is created under an
  explicit `$TMPDIR` only when it is absolute as given, has no control/DEL characters (before and after
  resolution), resolves to an existing writable directory and lies outside every git checkout; otherwise under
  the macOS temp root (or the platform temp dir).
- Leak scan: emails are counted by one linear regex pass with the same result as the frozen v5.2.1 counter, so
  a 256 KiB `a@a@...` flood stays under 25.0 ms (`leak_at_flood_256k` in `redos-bench`).

Known, deferred (N-3): cue 33 (`runs.`, 313 ms) is a short single-word cue from the greedy 2-line wrap of S12. The
S12 text is left unchanged so the existing offline pack stays byte-identical; rebalance it when the MP4 is
regenerated with Kokoro.

## 6. Before any upload (owner)

The pack is not an upload. Before a video link goes into the Writeup: render with Kokoro, get `V56_PACK_GO` (or
`V56_PACK_GO_PENDING_OWNER_LISTEN` when no ASR helper is available), listen once end to end, and pass a
cross-model blind review of this delta and the MP4.
