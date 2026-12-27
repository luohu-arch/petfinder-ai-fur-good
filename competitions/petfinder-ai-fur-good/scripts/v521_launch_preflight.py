#!/usr/bin/env python3
"""v5.2.1 launch preflight: Kokoro re-voice, final Writeup draft and hard gates (pure stdlib, 0 network).

It reads, and never writes, the v5.2.1 launch surfaces and checks that they agree:

  frozen v5.2   writeup/WRITEUP_V52.md, docs/v52_launch_card.md, scripts/v52_launch_preflight.py and the model
                bundle web/data/model_weights_v51.json are byte-pinned (the v5.2 record stays unchanged).
  draft         writeup/WRITEUP_V521_DRAFT.md is byte-pinned; its header names the unchanged v5.2 Writeup, the
                demo video placeholder and the code commit placeholder, each placeholder exactly once; every line
                that names v5.3 also says "0 export bytes" and none calls it shipped or on.
  card          docs/v521_launch_card.md is byte-pinned; each superseded value follows the word "superseded";
                v5.3 appears only as held back with 0 export bytes; "Pages /v52/ green" is a hard gate.
  render        the render folder holds exactly the 4 pinned files (MP4, SRT, QA JSON, contact sheet), each
                re-hashed; the QA JSON says V521_RENDER_QA_GO 22/0/0, audio backend kokoro, ASR WER <= 3% and an
                upload_gate of UPLOAD_READY_*; the SRT pin equals the renderer's EXPECT_SRT12.

Launch gates (fail closed, all required for exit 0):
  --blind-review-pass <ref>        a cross-model blind review of this delta and the MP4 passed
  --pages-v52-green                Pages /v52/ is green (hard gate before any paste or link)
  --video-url https://youtu.be/<11 chars>
  --code-commit <12-40 hex>        not the branch base and not a v5.2 commit
  --owner-listen-signoff <sha12>   only when upload_gate is UPLOAD_READY_PENDING_OWNER_LISTEN

Exit codes: 0 LAUNCH_GO; 1 a machine check failed; 2 bad command line or unsafe input; 5 HOLD (a launch gate is
missing or invalid). A machine failure (1) wins over 5.

  v521_launch_preflight.py pins
  v521_launch_preflight.py preflight --repo-root <competitions/petfinder-ai-fur-good> --render-dir <dir>
        [--blind-review-pass <ref>] [--pages-v52-green] [--video-url <url>] [--code-commit <hex>]
        [--owner-listen-signoff <sha12>] [--out <new.json>]

Nothing here pushes, deploys, uploads or opens a connection.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import unicodedata

SCHEMA = "petfinder-v521-launch-preflight/1"

FROZEN_V52 = {
    "writeup/WRITEUP_V52.md": "97dedcfb770a03d6becd702c066949cb5db5553c2488b069962c98e4259f3a19",
    "docs/v52_launch_card.md": "56448072e12e1e5928dcb6909db4791bfd4dbe0ba8fab2aeca13d833ce580f12",
    "scripts/v52_launch_preflight.py": "dee3abfa5cddbf7d986ae457c8e1b47edb6f201ee4b31bba9f72aa2dc1cc7306",
    "web/data/model_weights_v51.json": "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d",
}
DRAFT_PATH = "writeup/WRITEUP_V521_DRAFT.md"
DRAFT_SHA = "3a222087eca260460265e558617b5c02b56d381738a50ae20d07e85d04be5ad0"
DRAFT_WORDS = 1489
CARD_PATH = "docs/v521_launch_card.md"
CARD_SHA = "96ec8a38931cc35feac0a4d8a013390719283481551465af5bebc08892038845"
RENDERER_PATH = "scripts/v521_render_demo_video.py"

RENDER_FILES = {
    "v521_demo.mp4": (6514193, "8e29b87740574c55508137cff74c6f3ef8adea8cdb9f602bc820c4768ade1bfa"),
    "v521_demo.en.srt": (3696, "ecaa5cdbbd9444f477e379d6ff331c0407a472bff0ad49e02409a45f5a6cd86d"),
    "v521_render_qa.json": (15681, "254c719f5f0f70762613feb7adcd5ae3fb0777fffef89f35c5ce181f67cb6bc5"),
    "v521_contact_sheet.png": (769359, "f53d911de353440aa655ab2b4f1e03ffa370ac571d05758040093013b0fe85c7"),
}
MANIFEST12 = "f6d686fe0667"
QA_COUNTS = {"pass": 22, "fail": 0, "not_run": 0}
ASR_WER_MAX = 0.03
GATE_READY = "UPLOAD_READY_AFTER_BLIND_REVIEW"
GATE_LISTEN = "UPLOAD_READY_PENDING_OWNER_LISTEN"

HEADER_REPO_LINE = "The v5.2 Writeup in the repository (`97dedcfb770a`) is unchanged."
VIDEO_PLACEHOLDER = "[[PENDING_V521_VIDEO_URL]]"
COMMIT_PLACEHOLDER = "[[PENDING_V521_CODE_COMMIT]]"
HEADER_VIDEO_LINE = "> Demo video: " + VIDEO_PLACEHOLDER

# Values replaced by this release; on the card each may appear only right after the word "superseded".
# (The v5.2 Writeup 97dedcfb770a is not superseded in the repository: it stays the v5.2 record.)
SUPERSEDED = ("ecbeb7cb2e03", "897b10162eab", "1b13d02b16ee", "7f437249da4e")
# Current pins the card must name.
CARD_CURRENT = ("3a222087eca2", "8e29b8774057", "ecaa5cdbbd94", "254c719f5f0f", "f53d911de353", "f6d686fe0667",
                "bf84f90a4bc8")
CARD_REQUIRED_PHRASES = ("the v5.2 writeup in the repository (`97dedcfb770a`) is unchanged",
                         "pages /v52/ green", "this is a hard gate", "kokoro-82m (apache-2.0",
                         "0 export bytes", "blind review")
# Commits that may not fill [[PENDING_V521_CODE_COMMIT]]: the branch base (Item 530) and the v5.2 commits.
REFUSED_COMMITS = ("7f131671d676", "fb9a08d6fccb", "98bddabe2d60", "11b49a27979a", "7c36f0e1dc9c",
                   "f77461eeaa53", "bb04c28c3c21")
V53_BAD = re.compile(r"\b(shipped|default-on|enabled|is on|turned on|exported to|now live)\b")

YOUTU_RE = re.compile(r"\Ahttps://youtu\.be/[A-Za-z0-9_-]{11}\Z")
COMMIT_RE = re.compile(r"\A[0-9a-f]{12,40}\Z")
REF_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_.:-]{3,63}\Z")
SHA12_RE = re.compile(r"\A[0-9a-f]{12}\Z")
_INVISIBLE = {"Cf", "Cc", "Zl", "Zp"}

MAX_TEXT = 1 << 20
MAX_QA = 1 << 20


class Unsafe(Exception):
    """Bad command line or unsafe input (exit 2)."""


def fold(text):
    """NFKC, invisible characters removed, dash look-alikes folded, whitespace collapsed, lower case."""
    t = unicodedata.normalize("NFKC", text)
    t = "".join(" " if c in "\t\n\r" else c for c in t if c in "\t\n\r" or unicodedata.category(c) not in _INVISIBLE)
    t = re.sub(r"[\u2010-\u2015\u2212\ufe58\ufe63\uff0d]", "-", t)
    return re.sub(r"[ \u00a0]+", " ", t).lower()


def _read_regular(path, limit):
    try:
        st = os.lstat(path)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
        return None
    with open(path, "rb") as fh:
        data = fh.read(limit + 1)
    return data if len(data) <= limit else None


def sha256_file(path):
    try:
        st = os.lstat(path)
    except OSError:
        return None, None
    if not stat.S_ISREG(st.st_mode):
        return None, None
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
            n += len(block)
    return n, h.hexdigest()


def _check(checks, cid, ok, detail):
    checks.append({"id": cid, "ok": bool(ok), "detail": detail})


def count_words(text):
    """Runs of non-whitespace (the rule of the judge-leap verifier)."""
    return len(re.findall(r"\S+", text))


def check_draft_text(text):
    """Return a list of problems with the draft header, placeholders and v5.3 lines (empty when clean)."""
    problems = []
    lines = text.split("\n")
    header = []
    for line in lines[1:]:
        if line.startswith(">") or not line.strip():
            if line.startswith(">"):
                header.append(line)
            elif header:
                break
        else:
            break
    if sum(HEADER_REPO_LINE in h for h in header) != 1:
        problems.append("header must name the unchanged v5.2 Writeup once")
    if sum(h == HEADER_VIDEO_LINE for h in header) != 1:
        problems.append("header must carry the demo video placeholder line once")
    if sum(COMMIT_PLACEHOLDER in h for h in header) != 1:
        problems.append("header must carry the code commit placeholder once")
    for ph in (VIDEO_PLACEHOLDER, COMMIT_PLACEHOLDER):
        if text.count(ph) != 1:
            problems.append("placeholder %s must appear exactly once" % ph)
    if re.search(r"\[\[PENDING_V52_", text):
        problems.append("v5.2 placeholder found")
    words = count_words(text)
    if words > 1500:
        problems.append("draft has %d words, over 1,500" % words)
    for i, line in enumerate(lines, 1):
        f = fold(line)
        if "v5.3" in f:
            if "0 export bytes" not in f:
                problems.append("line %d names v5.3 without 0 export bytes" % i)
            if V53_BAD.search(f):
                problems.append("line %d calls v5.3 shipped or on" % i)
    return problems


def check_card_text(text):
    """Return a list of problems with the launch card wording (empty when clean)."""
    problems = []
    f = fold(text)
    for value in SUPERSEDED:
        for m in re.finditer(re.escape(value), f):
            before = f[max(0, m.start() - 40):m.start()]
            if not re.search(r"superseded:? `?\Z", before):
                problems.append("superseded value %s not marked superseded" % value)
                break
    for value in CARD_CURRENT:
        if value not in f:
            problems.append("current pin %s missing" % value)
    for phrase in CARD_REQUIRED_PHRASES:
        if phrase not in f:
            problems.append("required phrase missing: %s" % phrase)
    for i, line in enumerate(text.split("\n"), 1):
        fl = fold(line)
        if "v5.3" in fl and not fl.startswith("#"):
            if "held back" not in fl and "0 export bytes" not in fl:
                problems.append("line %d names v5.3 without held back / 0 export bytes" % i)
            if V53_BAD.search(fl):
                problems.append("line %d calls v5.3 shipped or on" % i)
    if "held back" not in f:
        problems.append("v5.3 must be described as held back")
    if re.search(r"pre" + r"view", f):
        problems.append("forbidden wording")
    return problems


def check_qa(qa):
    """Return (problems, upload_gate_status) for a parsed render QA JSON."""
    problems = []
    if not isinstance(qa, dict):
        return ["QA JSON is not an object"], None
    if qa.get("schema") != "petfinder-v521-demo-render-qa/1":
        problems.append("QA schema mismatch")
    if qa.get("verdict") != "V521_RENDER_QA_GO":
        problems.append("QA verdict is not V521_RENDER_QA_GO")
    if qa.get("counts") != QA_COUNTS:
        problems.append("QA counts are not 22/0/0")
    if qa.get("audio_backend") != "kokoro":
        problems.append("audio backend is not kokoro")
    if qa.get("manifest_sha12") != MANIFEST12:
        problems.append("manifest pin mismatch")
    asr = qa.get("asr")
    gate = qa.get("upload_gate")
    status = gate.get("status") if isinstance(gate, dict) else None
    if not isinstance(asr, dict):
        problems.append("ASR record missing")
    elif asr.get("status") == "ASR_PASS":
        edits, ref = asr.get("edits"), asr.get("ref_words")
        ok_nums = (isinstance(edits, int) and not isinstance(edits, bool) and isinstance(ref, int)
                   and not isinstance(ref, bool) and ref > 0 and edits >= 0)
        if not ok_nums or edits / ref > ASR_WER_MAX:
            problems.append("ASR WER above 3% or malformed")
        if status != GATE_READY:
            problems.append("ASR passed but upload_gate is not %s" % GATE_READY)
    elif asr.get("status") == "ASR_PENDING_OWNER_LISTEN":
        if status != GATE_LISTEN:
            problems.append("ASR pending but upload_gate is not %s" % GATE_LISTEN)
    else:
        problems.append("ASR status is not a pass")
    if status not in (GATE_READY, GATE_LISTEN):
        problems.append("upload_gate is not ready")
    return problems, status


def renderer_srt_pin(text):
    m = re.search(r'^EXPECT_SRT12 = "([0-9a-f]{12})"$', text, re.M)
    return m.group(1) if m else None


def gate_problems(args, upload_status):
    """Launch gate problems (exit 5 when non-empty); raises Unsafe on malformed values."""
    missing = []
    if args.blind_review_pass is None:
        missing.append("blind review pass not attested")
    elif not REF_RE.match(args.blind_review_pass):
        raise Unsafe("--blind-review-pass must be a short reference")
    if not args.pages_v52_green:
        missing.append("Pages /v52/ green not attested (hard gate)")
    if args.video_url is None:
        missing.append("video URL missing")
    elif not YOUTU_RE.match(args.video_url):
        missing.append("video URL must be https://youtu.be/<11 chars>")
    if args.code_commit is None:
        missing.append("code commit missing")
    elif not COMMIT_RE.match(args.code_commit):
        missing.append("code commit must be 12-40 lower-case hex")
    elif any(args.code_commit.startswith(r) or r.startswith(args.code_commit) for r in REFUSED_COMMITS):
        missing.append("code commit is the branch base or a v5.2 commit")
    if upload_status == GATE_LISTEN:
        mp4_12 = RENDER_FILES["v521_demo.mp4"][1][:12]
        if args.owner_listen_signoff != mp4_12:
            missing.append("owner listen sign-off must be %s" % mp4_12)
    elif args.owner_listen_signoff is not None and not SHA12_RE.match(args.owner_listen_signoff):
        raise Unsafe("--owner-listen-signoff must be 12 hex")
    return missing


def run_preflight(args):
    root = os.path.abspath(args.repo_root)
    rdir = os.path.abspath(args.render_dir)
    if not os.path.isdir(root) or os.path.islink(args.repo_root):
        raise Unsafe("--repo-root must be a real directory")
    if not os.path.isdir(rdir) or os.path.islink(args.render_dir):
        raise Unsafe("--render-dir must be a real directory")
    checks = []
    for rel, want in sorted(FROZEN_V52.items()):
        _n, got = sha256_file(os.path.join(root, rel))
        _check(checks, "frozen:" + rel, got == want, (got or "missing")[:12])
    draft_bytes = _read_regular(os.path.join(root, DRAFT_PATH), MAX_TEXT)
    _n, draft_sha = sha256_file(os.path.join(root, DRAFT_PATH))
    _check(checks, "draft:sha", draft_sha == DRAFT_SHA, (draft_sha or "missing")[:12])
    if draft_bytes is None:
        _check(checks, "draft:text", False, "unreadable")
        _check(checks, "draft:words", False, "unreadable")
    else:
        text = draft_bytes.decode("utf-8", "replace")
        probs = check_draft_text(text)
        _check(checks, "draft:text", not probs, probs or "ok")
        words = count_words(text)
        _check(checks, "draft:words", words == DRAFT_WORDS and words <= 1500, words)
    card_bytes = _read_regular(os.path.join(root, CARD_PATH), MAX_TEXT)
    _n, card_sha = sha256_file(os.path.join(root, CARD_PATH))
    _check(checks, "card:sha", card_sha == CARD_SHA, (card_sha or "missing")[:12])
    if card_bytes is None:
        _check(checks, "card:text", False, "unreadable")
    else:
        probs = check_card_text(card_bytes.decode("utf-8", "replace"))
        _check(checks, "card:text", not probs, probs or "ok")
    rend = _read_regular(os.path.join(root, RENDERER_PATH), MAX_TEXT)
    srt_pin = renderer_srt_pin(rend.decode("utf-8", "replace")) if rend is not None else None
    _check(checks, "renderer:srt_pin", srt_pin == RENDER_FILES["v521_demo.en.srt"][1][:12], srt_pin)
    names = sorted(os.listdir(rdir))
    _check(checks, "render:file_set", names == sorted(RENDER_FILES), names)
    for name, (size, sha) in sorted(RENDER_FILES.items()):
        n, got = sha256_file(os.path.join(rdir, name))
        _check(checks, "render:" + name, n == size and got == sha, [n, (got or "missing")[:12]])
    qa_bytes = _read_regular(os.path.join(rdir, "v521_render_qa.json"), MAX_QA)
    status = None
    try:
        qa = json.loads(qa_bytes.decode("utf-8")) if qa_bytes is not None else None
    except ValueError:
        qa = None
    if qa is None:
        _check(checks, "render:qa", False, "unreadable")
    else:
        probs, status = check_qa(qa)
        _check(checks, "render:qa", not probs, probs or "ok")
    failed = [c["id"] for c in checks if not c["ok"]]
    missing = gate_problems(args, status)
    if failed:
        rc, verdict = 1, "MACHINE_FAIL"
    elif missing:
        rc, verdict = 5, "HOLD"
    else:
        rc, verdict = 0, "LAUNCH_GO"
    report = {
        "schema": SCHEMA,
        "verdict": verdict,
        "exit_code": rc,
        "counts": {"pass": len(checks) - len(failed), "fail": len(failed)},
        "failed": failed,
        "gates_missing": missing,
        "upload_gate": status,
        "checks": checks,
    }
    return rc, report


def pins():
    return {
        "schema": SCHEMA,
        "frozen_v52": {k: v[:12] for k, v in sorted(FROZEN_V52.items())},
        "draft": {"path": DRAFT_PATH, "sha12": DRAFT_SHA[:12], "words": DRAFT_WORDS},
        "card": {"path": CARD_PATH, "sha12": CARD_SHA[:12]},
        "render": {k: {"bytes": v[0], "sha12": v[1][:12]} for k, v in sorted(RENDER_FILES.items())},
        "manifest_sha12": MANIFEST12,
        "superseded": list(SUPERSEDED),
        "refused_commits": list(REFUSED_COMMITS),
    }


def _write_new(path, payload):
    if os.path.lexists(path):
        raise Unsafe("--out must not exist")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(payload)


def build_parser():
    p = argparse.ArgumentParser(prog="v521_launch_preflight.py", description="v5.2.1 launch preflight")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("pins")
    q = sub.add_parser("preflight")
    q.add_argument("--repo-root", required=True)
    q.add_argument("--render-dir", required=True)
    q.add_argument("--blind-review-pass")
    q.add_argument("--pages-v52-green", action="store_true")
    q.add_argument("--video-url")
    q.add_argument("--code-commit")
    q.add_argument("--owner-listen-signoff")
    q.add_argument("--out")
    return p


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    try:
        if args.cmd == "pins":
            print(json.dumps(pins(), sort_keys=True))
            return 0
        if args.cmd != "preflight":
            parser.print_usage(sys.stderr)
            return 2
        rc, report = run_preflight(args)
        payload = json.dumps(report, sort_keys=True, indent=1) + "\n"
        if args.out:
            _write_new(args.out, payload)
        summary = {k: report[k] for k in ("verdict", "exit_code", "counts", "failed", "gates_missing",
                                          "upload_gate")}
        print(json.dumps(summary, sort_keys=True))
        return rc
    except Unsafe as exc:
        print("UNSAFE: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
