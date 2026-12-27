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

Paths (--model-dir, its model.bin and every --wav) must be absolute, free of control/DEL characters and raw '.'/'..'
segments, with no symlinked leaf or parent directory (the macOS /tmp and /var aliases excepted); each WAV is a
regular file of at most 64 MiB.

Exit codes: 0 done; 2 bad command line, unsafe path, unreadable or malformed model or audio, or faster-whisper
missing (stdout stays empty).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys

sys.dont_write_bytecode = True

_ID_RE = re.compile(r"S[0-9]{2}")
MAX_WAVS = 40
MAX_WAV_BYTES = 64 * 1024 * 1024


def _system_alias(d):
    """True for the top-level macOS aliases /tmp -> private/tmp and /var -> private/var."""
    if os.path.dirname(d) != os.sep or os.path.basename(d) not in ("tmp", "var"):
        return False
    try:
        target = os.readlink(d)
    except OSError:
        return False
    return target in ("private/" + os.path.basename(d), "/" + "private/" + os.path.basename(d))


def strict_path(path, what, kind):
    """Absolute path, no control/DEL characters or raw '.'/'..' segments, every parent a real directory (macOS
    /tmp and /var aliases excepted), the leaf (trailing '/' stripped) not a symlink and of the given kind ('dir',
    'file' for any regular file or 'wav' for a regular file of at most MAX_WAV_BYTES). Returns the path; raises
    ValueError (or OSError when a component is missing)."""
    if not isinstance(path, str) or not path or any(ord(c) < 0x20 or ord(c) == 0x7f for c in path):
        raise ValueError("%s: bad path" % what)
    if not os.path.isabs(path) or any(p in (".", "..") for p in path.split(os.sep)):
        raise ValueError("%s must be absolute without '.' or '..' segments" % what)
    p = path.rstrip(os.sep)
    if not p:
        raise ValueError("%s must not be the filesystem root" % what)
    d, chain = os.path.dirname(p), []
    while True:
        chain.append(d)
        if os.path.dirname(d) == d:
            break
        d = os.path.dirname(d)
    for d in reversed(chain):
        st = os.lstat(d)
        if stat.S_ISLNK(st.st_mode):
            if not _system_alias(d):
                raise ValueError("%s: symlinked parent directory" % what)
        elif not stat.S_ISDIR(st.st_mode):
            raise ValueError("%s: a parent is not a directory" % what)
    st = os.lstat(p)
    if kind == "dir" and not stat.S_ISDIR(st.st_mode):
        raise ValueError("%s must be a real directory" % what)
    if kind in ("file", "wav") and not stat.S_ISREG(st.st_mode):
        raise ValueError("%s must be a regular file" % what)
    if kind == "wav" and st.st_size > MAX_WAV_BYTES:
        raise ValueError("%s must be a regular file of at most %d bytes" % (what, MAX_WAV_BYTES))
    return p


def parse_wavs(items):
    """[(id, absolute path)] from S01=<path> items; ids unique and well formed, paths pass strict_path."""
    out = []
    seen = set()
    for it in items or ():
        sid, sep, path = it.partition("=")
        if not sep or not _ID_RE.fullmatch(sid) or sid in seen:
            raise ValueError("bad --wav %r" % it[:20])
        if path != path.rstrip(os.sep):
            raise ValueError("--wav %s: not a file path" % sid)
        strict_path(path, "--wav %s" % sid, "wav")
        seen.add(sid)
        out.append((sid, path))
    if not out or len(out) > MAX_WAVS:
        raise ValueError("need 1..%d --wav items" % MAX_WAVS)
    return out


def read_pcm16(path):
    """float32 samples of a 16 kHz mono 16-bit PCM WAV (ValueError otherwise)."""
    import wave
    w = wave.open(path, "rb")
    try:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000):
            raise ValueError("ASR audio must be 16 kHz mono 16-bit PCM")
        data = w.readframes(w.getnframes())
    finally:
        w.close()
    if not data or len(data) % 2:
        raise ValueError("ASR audio has no whole 16-bit samples")
    import numpy as np
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="v521_asr_roundtrip.py")
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--wav", action="append")
    try:
        a = ap.parse_args(argv)
        wavs = parse_wavs(a.wav)
        try:
            model_dir = strict_path(a.model_dir, "--model-dir", "dir")
            strict_path(os.path.join(model_dir, "model.bin"), "model.bin", "file")
        except (ValueError, OSError):
            raise ValueError("--model-dir must be an absolute local model directory") from None
        # Decode every WAV before loading the model: a malformed file fails closed here (exit 2, empty stdout).
        audio = [(sid, read_pcm16(path)) for sid, path in wavs]
        from faster_whisper import WhisperModel
    except (ValueError, OSError, ImportError, EOFError) as e:
        sys.stderr.write("error: %s\n" % (str(e)[:200] or type(e).__name__,))
        return 2
    except Exception as e:  # wave.Error and other decoder errors: still a clean exit 2
        sys.stderr.write("error: %s: %s\n" % (type(e).__name__, str(e)[:200]))
        return 2
    model = WhisperModel(model_dir, device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
    text = {}
    for sid, samples in audio:
        segs, _ = model.transcribe(samples, language="en", beam_size=5, condition_on_previous_text=False,
                                   vad_filter=False, temperature=0.0)
        text[sid] = " ".join(s.text.strip() for s in segs).strip()
    sys.stdout.write(json.dumps({"engine": "faster-whisper base.en int8 CPU (local files only)", "text": text},
                                sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
