#!/usr/bin/env python3
"""v5.2.1 offline ASR round trip helper (academic entry, 0 network, 0 GPU).

Run by scripts/v521_render_demo_video.py in a separate throwaway interpreter that has faster-whisper (MIT code, MIT
base.en weights) installed. It never downloads anything: --model-dir must be a local CTranslate2 model directory,
and the caller sets HF_HUB_OFFLINE=1. Each per-shot speech WAV must be 16 kHz mono 16-bit PCM (the renderer
resamples it with ffmpeg); it is read with the stdlib wave module, never a media decoder. It transcribes on the
CPU (int8, beam 5, English, no previous-text conditioning) and prints one JSON object
{"engine": ..., "text": {shot id: transcript}}.
The word error rate is computed by the renderer, not here.

  v521_asr_roundtrip.py --model-dir <dir> --wav S01=<file.wav> [--wav S02=<file.wav> ...]

Exit codes: 0 done; 2 bad command line, unreadable model or audio, or faster-whisper missing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True

_ID_RE = re.compile(r"S[0-9]{2}")
MAX_WAVS = 40


def parse_wavs(items):
    """[(id, absolute path)] from S01=<path> items; ids unique and well formed, paths absolute regular files."""
    out = []
    seen = set()
    for it in items or ():
        sid, sep, path = it.partition("=")
        if not sep or not _ID_RE.fullmatch(sid) or sid in seen:
            raise ValueError("bad --wav %r" % it[:20])
        if not os.path.isabs(path) or not os.path.isfile(path) or os.path.islink(path):
            raise ValueError("--wav %s: not an absolute regular file" % sid)
        seen.add(sid)
        out.append((sid, path))
    if not out or len(out) > MAX_WAVS:
        raise ValueError("need 1..%d --wav items" % MAX_WAVS)
    return out


def read_pcm16(path):
    """float32 samples of a 16 kHz mono 16-bit PCM WAV (ValueError otherwise)."""
    import wave
    import numpy as np
    w = wave.open(path, "rb")
    try:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000):
            raise ValueError("ASR audio must be 16 kHz mono 16-bit PCM")
        data = w.readframes(w.getnframes())
    finally:
        w.close()
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="v521_asr_roundtrip.py")
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--wav", action="append")
    try:
        a = ap.parse_args(argv)
        wavs = parse_wavs(a.wav)
        if not os.path.isabs(a.model_dir) or not os.path.isfile(os.path.join(a.model_dir, "model.bin")):
            raise ValueError("--model-dir must be an absolute local model directory")
        from faster_whisper import WhisperModel
    except (ValueError, ImportError) as e:
        sys.stderr.write("error: %s\n" % (str(e)[:200],))
        return 2
    model = WhisperModel(a.model_dir, device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
    text = {}
    for sid, path in wavs:
        segs, _ = model.transcribe(read_pcm16(path), language="en", beam_size=5, condition_on_previous_text=False,
                                   vad_filter=False, temperature=0.0)
        text[sid] = " ".join(s.text.strip() for s in segs).strip()
    sys.stdout.write(json.dumps({"engine": "faster-whisper base.en int8 CPU (local files only)", "text": text},
                                sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
