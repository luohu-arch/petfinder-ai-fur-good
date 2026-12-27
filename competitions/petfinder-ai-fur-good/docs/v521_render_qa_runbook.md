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
| `v521_demo.en.srt` | Sidecar captions, byte-identical to the release pack SRT (sha256 prefix `1b13d02b16ee`, 41 cues) |
| `v521_contact_sheet.png` | 6x5 tiles, one frame every 6 s, 480x270 each |
| `v521_render_qa.json` | Every QA number, the per-shot audio timing, the loudness passes and the leak scan (file names only, no paths) |

## Environment

- Tools on `PATH`: `ffmpeg` and `ffprobe` (any build with `libx264`, `loudnorm`, `ebur128`, `silencedetect`,
  `blackdetect`, `tile`; `libass`/`freetype` are **not** needed) and macOS `say`.
- Pillow for the card backend, installed only into a throwaway virtual environment inside a fresh temp directory,
  from the local wheel cache (`uv venv -p 3.12 "$T/v"`, then `uv pip install --offline -p "$T/v/bin/python" pillow`).
  If the offline install fails, stop: never fall back to the network. Delete `$T` when done.
- System fonts: `HelveticaNeue.ttc` (captions, footer) and `Avenir Next.ttc` (cards).
- Python hygiene on every call: `unset PYTHONWARNINGS; export PYTHONDONTWRITEBYTECODE=1`, and run Python with `-B -W error`.

## Steps

1. Preflight (read-only, pure stdlib, any Python 3.9+):
   `python3 -B -W error scripts/v521_render_demo_video.py preflight --repo-root . --train-csv <train.csv>`
   must print `V521_RENDER_PREFLIGHT_GO`: the release pack check passes 17/0/0 with the id scan, the SRT and manifest
   hash prefixes are `1b13d02b16ee` and `7f437249da4e`, the 11 shots are contiguous from 0.0 to 172.5 s (169.5 s
   narrated) and the 41 cues have at most 2 lines of at most 42 characters, each shot's cues starting at the shot start
   and ending at its end (within 0.1 s).
2. Render into a new or empty directory outside the checkout:
   `"$T/v/bin/python" -B -W error scripts/v521_render_demo_video.py render --repo-root . --train-csv <train.csv> --out-dir <render-dir>`
   The command refuses (exit 2, empty stdout) a relative path, raw `.`/`..` segments, control characters, a symlinked
   leaf or parent (the macOS `/tmp` and `/var` aliases excepted), a FIFO or file, a non-empty directory, or any path
   inside a git checkout (this one or any other, such as a sibling worktree). The standalone `qa` command applies the
   same path rules to its `--out-dir`.
3. The render runs the QA itself. To re-run only the QA on an existing render directory (it refuses to overwrite an
   existing contact sheet or QA JSON): `... qa --repo-root . --train-csv <train.csv> --out-dir <render-dir>`.

Exit codes: 0 every check passed; 1 a fail-closed condition (a shot that does not fit, loudness out of range, any QA
failure); 2 bad input, unsafe path or a missing tool.

## How the narration is fitted

The approved neural voice is not available offline on this host, so the narration uses the macOS `say` engine and the
QA JSON records `audio_backend: macos_say_fallback`. Each shot is synthesised on its own. The speaking rate is searched
per shot (140 to 260 say words per minute) so that a 0.15 s lead-in plus the speech ends at least 0.10 s before the
shot's slot ends, aiming at about 96 % of that budget so the speech tracks the shot-timed captions. If no rate fits, the
render fails closed; speech is never cut by a `-t` trim. Each shot is resampled to 48 kHz stereo and padded with
silence to its exact slot, so the joined track is exactly 172.5 s. The 3.0 s title card is silent.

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

Card layout rules: `|` separates bullets in the sealed on-screen text, except that a run of bare two-letter language
codes stays with the item after it (S04 shows one bullet `EN | BM | ZH poster`, not three). The body font steps down
from 60 px to 32 px until the wrapped bullets fit the card both vertically (y 180 to 800) and horizontally (every line
inside the 1,570 px text column, x 200 to 1770); a single word that is too wide at 32 px fails the render closed instead of being
clipped (S10 drops to 48 px so the notebook link stays inside the column). The title card fails closed on an empty or
too-wide line, and a caption line that is empty or blank is refused.

Determinism: the encoder runs with `-threads 1`, `+bitexact` flags and stripped metadata, so two renders on the same
host give byte-identical files. The `say` voice output is a host dependency: a different macOS release or voice
version can change the narration and therefore the MP4 bytes, so compare renders on one host.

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
| SRT | Sidecar equals the pack SRT (prefix `1b13d02b16ee`); 41 cues re-validated against the shot slots |
| caption layout | Measured on the decoded video in both `render` and standalone `qa` (never assumed): one frame per cue (41), gray rows y 968 to 1007; every frame shows a dark caption box whose lowest row is at or above y=988, and the gap rows y 989 to 1003 above the footer stay light. `render` also requires the drawn box bottom to be at most y=988 |
| contact sheet | 2880x1350 PNG, 6x5 tiles |
| parsers | `loudnorm`, `ebur128`, `volumedetect`, `silencedetect` and `blackdetect` values must be finite plain numbers; a truncated or malformed MP4 box, a repeated or over-64-MiB `moov`, or a truncated PNG chunk, bad IHDR, missing IEND or corrupt/oversized compressed text chunk fails closed (exit 1) |
| leak scan | MP4 tags, printable strings of the `moov` box, SRT, manifest, contact-sheet text chunks (compressed `zTXt`/`iTXt` are inflated first) and the QA JSON itself, raw and as decoded string values; path markers also match JSON-escaped forms (`\/`, `\u002f`, `\u005c`, doubled backslashes): 0 e-mails, 0 home or temp paths, 0 identity terms outside the academic scope, 0 non-ASCII characters, and with `--train-csv` 0 of 5,595 RescuerIDs / 14,993 PetIDs |

## Before any upload (owner steps, not automated)

The QA JSON carries `upload_gate: HOLD_OWNER_REVIEW` on purpose:

- The end card shows the sealed script's voice disclosure (Kokoro-82M), but this render's narration is the macOS
  `say` fallback. Either re-voice with the approved Kokoro voice, or amend the disclosure in a reviewed script change,
  before publishing.
- A human listens end to end (proper nouns, no truncated sentences, disclosure present); no offline speech recogniser
  is cached, so the automatic transcript check is recorded as skipped.
- The system voice terms for a public video are checked by the owner.
- Look at the contact sheet and one full frame per shot for clipped text.

Upload itself is a separate, explicitly approved step.
