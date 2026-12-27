# AI Fur Good v5.2.1 offline demo render and QA runbook

Academic entry `luohu-arch`. This runbook drives `scripts/v521_render_demo_video.py`, which turns the sealed v5.2.1
demo script (`docs/v521_demo_video_script.md`, checked by `scripts/v521_demo_video_pack.py`) into a 172.5 s card
video with burned captions, entirely offline: 0 GPU, 0 network, 0 browser, $0. Nothing under `web/`, the Writeups,
the launch card, the preflight, the judge-leap verifier or the release pack changes, and no media file is ever
committed: every output goes to a render directory outside the checkout.

## What it produces

| File | What it is |
|---|---|
| `v521_demo.mp4` | 1920x1080, H.264 High, yuv420p, 30/1 fps, crf 20; AAC-LC 48 kHz stereo; `+faststart`; container metadata stripped; exactly 172.5 s |
| `v521_demo.en.srt` | Sidecar captions, byte-identical to the release pack SRT (sha256 prefix `ecaa5cdbbd94`, 40 cues) |
| `v521_contact_sheet.png` | 6x5 tiles, one frame every 6 s, 480x270 each |
| `v521_render_qa.json` | Every QA number, the per-shot audio timing, the loudness passes and the leak scan (file names only, no paths) |

## Environment

- Tools on `PATH`: `ffmpeg` and `ffprobe` (any build with `libx264`, `loudnorm`, `ebur128`, `silencedetect`,
  `blackdetect`, `tile`; `libass`/`freetype` are **not** needed). macOS `say` only for `--voice-backend say`.
- A throwaway virtual environment inside a fresh private temp directory `$T` (`mktemp -d`), deleted when done:
  `uv venv -p 3.12 "$T/v"`, then `uv pip install -p "$T/v/bin/python" onnxruntime numpy pillow 'misaki[en]'` plus
  spaCy's `en_core_web_sm` 3.8.0 wheel; then uninstall the GPL front ends and anything that pulls torch
  (`phonemizer-fork espeakng-loader torch spacy-curated-transformers`). The renderer refuses to start if
  `phonemizer`, `espeakng_loader`, `kokoro_onnx`, `sherpa_onnx` or `piper` can be imported or `espeak`/`espeak-ng`
  is on `PATH`.
- Kokoro-82M v1.0 (Apache-2.0), fetched once into `$T/m`: `kokoro-v1.0.int8.onnx` and `voices-v1.0.bin` from the
  `thewh1teagle/kokoro-onnx` release `model-files-v1.0` (weights only, the wrapper is never installed) and
  `config.json` from `hexgrad/Kokoro-82M`. The renderer checks the full SHA-256 of all three (prefixes
  `6e742170d309`, `bca610b8308e`, `5abb01e2403b`) and fails closed on any mismatch, symlink or missing file.
- Optional ASR round trip: a second throwaway venv `$T/asr` with `faster-whisper` (MIT) and the
  `Systran/faster-whisper-base.en` files (MIT) in `$T/wm`. It runs with `HF_HUB_OFFLINE=1` and local files only.
- System fonts: `HelveticaNeue.ttc` (captions, footer) and `Avenir Next.ttc` (cards).
- Python hygiene on every call: `unset PYTHONWARNINGS; export PYTHONDONTWRITEBYTECODE=1`, and run Python with `-B -W error`.

## Steps

1. Preflight (read-only, pure stdlib, any Python 3.9+):
   `python3 -B -W error scripts/v521_render_demo_video.py preflight --repo-root . --train-csv <train.csv>`
   must print `V521_RENDER_PREFLIGHT_GO`: the release pack check passes 17/0/0 with the id scan, the SRT and manifest
   hash prefixes are `ecaa5cdbbd94` and `f6d686fe0667`, the 11 shots are contiguous from 0.0 to 172.5 s (169.5 s
   narrated) and the 40 cues have at most 2 lines of at most 42 characters, each shot's cues starting at the shot start
   and ending at its end (within 0.1 s).
2. Render into a new or empty directory outside the checkout:
   `"$T/v/bin/python" -B scripts/v521_render_demo_video.py render --repo-root . --train-csv <train.csv> --out-dir <render-dir> --voice-backend kokoro --kokoro-model-dir "$T/m" --asr-python "$T/asr/bin/python" --asr-model-dir "$T/wm"`
   (`--voice` defaults to `am_michael`; `--voice-backend say` is for local dry runs only and is never publishable.)
   The command refuses (exit 2, empty stdout) a relative path, raw `.`/`..` segments, control characters, a symlinked
   leaf or parent (the macOS `/tmp` and `/var` aliases excepted), a FIFO or file, a non-empty directory, or any path
   inside a git checkout (this one or any other, such as a sibling worktree). The standalone `qa` command applies the
   same path rules to its `--out-dir`.
3. The render runs the QA itself. To re-run only the QA on an existing render directory (it refuses to overwrite an
   existing contact sheet or QA JSON): `... qa --repo-root . --train-csv <train.csv> --out-dir <render-dir>`.

Exit codes: 0 every check passed; 1 a fail-closed condition (a shot that does not fit, loudness out of range, any QA
failure); 2 bad input, unsafe path or a missing tool.

## How the narration is fitted

The narration is Kokoro-82M (`am_michael`) through raw `onnxruntime` on the CPU (1 thread, so runs repeat) with the
misaki G2P (`fallback=None`). Each sentence is first turned into a digit-free spoken form by the renderer itself
(`28%` -> "twenty eight percent", `R3` -> "R three", `RM250` -> "two hundred fifty ringgit", `$0.0847` -> "eight
point four seven cents", `v5.3.1` -> "version five point three point one"), so misaki never calls `num2words`
(LGPL); a call counter fails the render if it ever does, and any word misaki cannot phonemise fails it closed too
(a few names get G2P-only respellings such as "Bah-hah-sah Mah-lie-you"). Sentences are joined with 110 ms pauses.

Per shot, the slowest speed in 1.20, 1.25, 1.30, 1.35, 1.40 whose speech fits is used: a 0.15 s lead-in plus the
speech must end at least 0.10 s before the shot's slot ends, otherwise the render fails closed; speech is never cut
by a `-t` trim. The shot slots were balanced so that nine shots run at 1.30 and the number-dense cost ledger (S07)
at 1.35. The QA JSON records each shot's `speed` (or `say_rate_param` for the `say` backend, the `say -r` setting)
and its measured `effective_wpm` (written words over speech time). Each shot is resampled to 48 kHz stereo and padded
with silence to its exact slot, so the joined track is exactly 172.5 s. The 3.0 s title card is silent.

ASR round trip: the unpadded speech of every shot is resampled to 16 kHz and transcribed by
`scripts/v521_asr_roundtrip.py` in the ASR venv (faster-whisper base.en, int8, CPU, local files only). The renderer
computes the word error rate against the script after the same normalisation on both sides (spoken numbers, lower
case, punctuation removed, a few shared canonical spellings such as write-up/Writeup); homophones are not merged.
WER at most 3 % is `ASR_PASS`; above it is `ASR_FAIL_WER` and the render exits 1; if no ASR can run the record is
`ASR_PENDING_OWNER_LISTEN` and the build does not fail.

Loudness is set in three passes: `loudnorm` measures (target -16 LUFS, -2.0 dBTP aim, LRA 11), `loudnorm` applies the
measured values in linear mode, then an exact gain trim brings the integrated loudness to -16.0 LUFS while keeping the
true peak at least 0.4 dB under the -1.5 dBTP ceiling. The trimmed PCM is re-measured with `ebur128` and the render
fails closed if it is outside -16.0 +/- 0.5 LUFS or above -1.5 dBTP.

## How the picture is made

Pillow draws one card per shot (header with shot id and chapter, progress rule, the shot's on-screen lines as bullets,
a fixed footer band from y=1004) and burns each caption cue in a dark box whose bottom edge is at y=988. The end card
also shows the two pinned links and the repository name. Frames are streamed as raw RGB to `ffmpeg` (5,175 frames at
30 fps, each frame showing the shot and cue active at its timestamp). The `subtitles`, `ass` and `drawtext` filters
are never used; every ffmpeg command is checked for them before it runs, in every form (`name=...`, an instance label
such as `name@x=...`, or the bare name).

Card layout rules: `|` separates bullets in the on-screen text, except that a run of bare two-letter language
codes stays with the item after it (S04 now reads `EN, BM and ZH poster`). The body font steps down
from 60 px to 32 px until the wrapped bullets fit the card both vertically (y 180 to 800) and horizontally (every line
inside the 1,570 px text column, x 200 to 1770); a single word that is too wide at 32 px fails the render closed instead of being
clipped (S10 drops to 48 px so the notebook link stays inside the column). The title card fails closed on an empty or
too-wide line, and a caption line that is empty or blank is refused.

Determinism: the encoder runs with `-threads 1`, `+bitexact` flags and stripped metadata, and Kokoro runs on one
CPU thread with pinned weights, so two renders on the same host and library versions give the same files. A
different `onnxruntime`, misaki or ffmpeg build can change the audio bytes, so compare renders on one setup.

## QA checks (all must pass)

| Check | Rule |
|---|---|
| `ffprobe` | 1 video + 1 audio stream; h264 High; 1920x1080; yuv420p; 30/1; exactly 5,175 frames; aac LC 48000 Hz 2 ch; duration 172.5 +/- 0.1 s (at most 175.0 s preferred, 180.0 s hard cap) |
| metadata | Only `major_brand`, `minor_version`, `compatible_brands`, `encoder` container tags and `language`, `handler_name`, `vendor_id`, `encoder` stream tags |
| faststart | `moov` before `mdat` among the top-level boxes |
| `ebur128` | Integrated -16.0 +/- 0.5 LUFS, true peak at most -1.5 dBTP, LRA at most 11 LU |
| `volumedetect` | `max_volume` below 0 dB (no clipping) |
| `silencedetect` | No run of 5.0 s or more at -45 dB |
| `blackdetect` | No black run over 0.5 s |
| SRT | Sidecar equals the pack SRT (prefix `ecaa5cdbbd94`); 40 cues re-validated against the shot slots |
| caption layout | Measured on the decoded video in both `render` and standalone `qa` (never assumed): one frame per cue (40), gray rows y 968 to 1007; every frame shows a dark caption box whose lowest row is at or above y=988, and the gap rows y 989 to 1003 above the footer stay light. `render` also requires the drawn box bottom to be at most y=988 |
| contact sheet | 2880x1350 PNG, 6x5 tiles |
| parsers | `loudnorm`, `ebur128`, `volumedetect`, `silencedetect` and `blackdetect` values must be finite plain numbers; a truncated or malformed MP4 box, a repeated or over-64-MiB `moov`, or a truncated PNG chunk, bad IHDR, missing IEND or corrupt/oversized compressed text chunk fails closed (exit 1) |
| leak scan | MP4 tags, printable strings of the `moov` box, SRT, manifest, contact-sheet text chunks (compressed `zTXt`/`iTXt` are inflated first) and the QA JSON itself, raw and as decoded string values; path markers also match JSON-escaped forms (`\/`, `\u002f`, `\u005c`, doubled backslashes): 0 e-mails, 0 home or temp paths, 0 identity terms outside the academic scope, 0 non-ASCII characters, and with `--train-csv` 0 of 5,595 RescuerIDs / 14,993 PetIDs |

## Upload gate

The render QA JSON computes `upload_gate` honestly:

| Condition | `upload_gate.status` |
|---|---|
| Kokoro audio, end card discloses "Kokoro-82M, Apache-2.0", QA `V521_RENDER_QA_GO`, `ASR_PASS` | `UPLOAD_READY_AFTER_BLIND_REVIEW` |
| Same, but no ASR could run (`ASR_PENDING_OWNER_LISTEN`) | `UPLOAD_READY_PENDING_OWNER_LISTEN` |
| `say` backend (the macOS voice licence forbids public sharing), disclosure mismatch, any QA failure or missing id scan, `ASR_FAIL_WER` | `HOLD_OWNER_REVIEW` |
| Standalone `qa` (it cannot attest the voice or the ASR; the render QA JSON is the upload record) | `HOLD_OWNER_REVIEW` |

Even when ready, the reasons list the two steps that remain: a cross-model blind review of this delta and the MP4,
and Pages `/v52/` green before the Writeup is pasted (`docs/v521_launch_card.md`,
`scripts/v521_launch_preflight.py`). Look at the contact sheet and one full frame per shot for clipped text. Upload
itself is a separate step.
