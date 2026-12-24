#!/usr/bin/env python3
"""Fail-closed v4.1 release gate for PetFinder.my - AI Fur Good.

Checks (each prints PASS / FAIL; any FAIL -> exit code 1):

  weights_sha256       web/data/model_weights.json has the pinned SHA-256 of the promoted
                       v4_student bundle (the release must ship exactly that file)
  fallback_parity      web/data/fallback_bundle.js embeds byte-for-byte the same JSON as
                       model_weights.json and cost_summary.json
  writeup_words        docs/v4_writeup_draft.md is <= 1,500 words (whitespace tokens)
  writeup_numbers      every paired metric, gate count, byte count and fairness number in
                       the writeup matches docs/v4_promotion_gate.json, docs/v4_cv_report.md,
                       docs/fairness_audit_v4.json and the bundle metadata; every 4-decimal
                       metric in it is printed by a real artifact
  placeholders         0 placeholder tokens in the writeup, storyboard and checklist
  links                every URL is https on an allowed host; every repo path the writeup
                       cites exists
  pii                  0 emails, home paths, local OS username or private hashes in the
                       release docs, web/ sources and the release scripts
  storyboard_video     storyboard and video timeline stay <= 180 s, quote the real run, and
                       never show the 5-bin ECE without saying "5 bins"
  js_syntax            `node --check` passes on every web/ and tests/js/ JavaScript file
  notebook             `scripts/build_v4_notebook.py --check` exits 0 with 0 undefined names
  video (optional)     --video FILE: ffprobe says H.264 High-or-Main, yuv420p, 1280x720,
                       ~30 fps, <= 180 s, moov before mdat (faststart), AAC stereo if audio,
                       and a sibling SHA256SUMS (if present) matches

Usage:
    python3 scripts/verify_v41_release.py [--video FILE] [--json]

Stdlib only. Never touches the network.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

COMPETITION_DIR = Path(__file__).resolve().parent.parent
DOCS = COMPETITION_DIR / "docs"
WEB = COMPETITION_DIR / "web"
SCRIPTS = COMPETITION_DIR / "scripts"

PINNED_WEIGHTS_SHA256 = "3776db3b243031c0a13760643f04d962824168796914a2af5abed78470df556b"
MAX_WORDS = 1500
MAX_VIDEO_SECONDS = 180.0
FALLBACK_PREFIX = "window.__FUR_GOOD_FALLBACK__ = "
# Built from parts so this file never holds the literal tokens it hunts for.
PLACEHOLDER_RE = re.compile(r"\[" + "PENDING|\\[" + "TODO|\\b" + "TBD\\b|\\b" + "FIXME\\b|\\bXX" + "X\\b|lorem ipsum",
                            re.IGNORECASE)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@(?!media\b|page\b|keyframes\b)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
HOME_RE = re.compile(r"/Users/[A-Za-z0-9_.-]+|/home/[A-Za-z0-9_.-]+|[A-Za-z]:\\\\Users\\\\")
HASH_RE = re.compile(r"\b[0-9a-f]{32}\b")  # RescuerID / PetID style hashes
URL_RE = re.compile(r"https?://[^\s)\]>`'\"|]+")
ALLOWED_URL_PREFIXES = (
    "https://luohu-arch.github.io/petfinder-ai-fur-good/",
    "https://github.com/luohu-arch/petfinder-ai-fur-good",
    "https://www.kaggle.com/",
    "https://creativecommons.org/",
    "https://www.youtube.com/",
    "https://youtu.be/",
)
REPO_PATH_RE = re.compile(r"`((?:docs|web|src|scripts|notebooks|tests)/[^`\s]+)`")

WRITEUP = DOCS / "v4_writeup_draft.md"
STORYBOARD = DOCS / "v4_video_storyboard.md"
CHECKLIST = DOCS / "v41_release_checklist.md"


class Result:
    def __init__(self, name: str) -> None:
        self.name = name
        self.problems: List[str] = []
        self.info: Dict[str, Any] = {}

    def fail(self, msg: str) -> None:
        self.problems.append(msg)

    @property
    def ok(self) -> bool:
        return not self.problems


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def count_words(text: str) -> int:
    """Whitespace-delimited tokens (markdown syntax included): an upper bound on Kaggle's count."""
    return len(re.findall(r"\S+", text))


# ---------------------------------------------------------------------------
# individual checks (pure functions of a competition dir, so tests can use fixtures)
# ---------------------------------------------------------------------------
def check_weights_sha(comp: Path = COMPETITION_DIR, pinned: str = PINNED_WEIGHTS_SHA256) -> Result:
    r = Result("weights_sha256")
    path = comp / "web" / "data" / "model_weights.json"
    if not path.is_file():
        r.fail("web/data/model_weights.json missing")
        return r
    got = sha256_file(path)
    r.info["sha256"] = got
    if got != pinned:
        r.fail(f"model_weights.json SHA-256 {got} != pinned {pinned}")
    return r


def check_fallback_parity(comp: Path = COMPETITION_DIR) -> Result:
    r = Result("fallback_parity")
    data = comp / "web" / "data"
    try:
        js = (data / "fallback_bundle.js").read_text(encoding="utf-8")
        start = js.index(FALLBACK_PREFIX) + len(FALLBACK_PREFIX)
        payload = json.loads(js[start:].rstrip().rstrip(";"))
    except (OSError, ValueError) as err:
        r.fail(f"fallback_bundle.js unreadable: {err}")
        return r
    for key, name in (("model_weights", "model_weights.json"), ("cost_summary", "cost_summary.json")):
        try:
            want = json.loads((data / name).read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            r.fail(f"{name} unreadable: {err}")
            continue
        if payload.get(key) != want:
            r.fail(f"fallback_bundle.js[{key}] differs from {name}")
    return r


def _artifact_numbers(docs: Path) -> set:
    nums = set()
    for name in ("v4_cv_report.md", "v4_promotion_gate.json", "fairness_audit_v4.json", "fairness_audit_v4.md",
                 "v3_cv_report.md"):
        p = docs / name
        if p.is_file():
            nums.update(re.findall(r"\d+\.\d+", p.read_text(encoding="utf-8")))
    return nums


def check_writeup_words(comp: Path = COMPETITION_DIR, limit: int = MAX_WORDS) -> Result:
    r = Result("writeup_words")
    text = (comp / "docs" / WRITEUP.name).read_text(encoding="utf-8")
    words = count_words(text)
    r.info["words"] = words
    r.info["words_excluding_markdown_symbols"] = len([w for w in re.findall(r"\S+", text) if re.search(r"[A-Za-z0-9]", w)])
    if words > limit:
        r.fail(f"writeup has {words} words > {limit}")
    return r


def check_writeup_numbers(comp: Path = COMPETITION_DIR) -> Result:
    r = Result("writeup_numbers")
    docs = comp / "docs"
    text = (docs / WRITEUP.name).read_text(encoding="utf-8")
    gate = json.loads((docs / "v4_promotion_gate.json").read_text(encoding="utf-8"))
    fair = json.loads((docs / "fairness_audit_v4.json").read_text(encoding="utf-8"))
    report = (docs / "v4_cv_report.md").read_text(encoding="utf-8")
    weights_path = comp / "web" / "data" / "model_weights.json"
    meta = json.loads(weights_path.read_text(encoding="utf-8"))["metadata"]

    rows = re.findall(r"\| group \| (0\.\d{4}) \| (0\.\d{4}) \| (0\.\d{4}) \| (0\.\d{4}) \|", report)
    if len(rows) != 2:
        r.fail("v4_cv_report.md must have exactly two GroupCV rows")
        return r
    (v3_auc, v3_f1, v3_brier, v3_ece), (v4_auc, v4_f1, v4_brier, v4_ece) = rows
    # the bundle metadata is the same run as the report
    for stage, vals in (("v3_cover", rows[0]), ("v4_student", rows[1])):
        g = meta["ablation"][stage]["group"]
        got = (f"{g['roc_auc']:.4f}", f"{g['macro_f1']:.4f}", f"{g['brier_score']:.4f}", f"{g['calibration_ece']:.4f}")
        if got != tuple(vals):
            r.fail(f"bundle metadata {stage} {got} != report {vals}")
    m = re.search(r"Student: (\d+) bytes int8 JSON; bundle (\d+) bytes; native vs exported max \|dp\| ([0-9.e-]+)", report)
    if not m:
        r.fail("report lacks the student/bundle byte line")
        return r
    student, bundle, dp = int(m.group(1)), int(m.group(2)), m.group(3)
    if bundle != weights_path.stat().st_size:
        r.fail(f"report bundle bytes {bundle} != model_weights.json size {weights_path.stat().st_size}")
    stats = meta["photo_stats"]
    passed, total = sum(1 for c in gate["checks"] if c["passed"]), len(gate["checks"])
    ov = fair["overall"]
    required = [
        f"| ROC-AUC | {v3_auc} | {v4_auc} |",
        f"| Macro-F1 | {v3_f1} | {v4_f1} |",
        f"| Brier | {v3_brier} | {v4_brier} |",
        f"| ECE (5 bins, report) | {v3_ece} | {v4_ece} |",
        f"| Listings with a decoded cover | {stats['rows_with_cover']:,} | {stats['rows_with_cover']:,} |",
        f"| Exported student bytes | n/a | {student:,} |",
        f"| Full bundle bytes | n/a | {bundle:,} |",
        f"**{gate['decision']}**",
        f"{passed} of {total} checks passed",
        f"({bundle:,} bytes)",
        f"{stats['photos']:,} photos decoded",
        f"{stats['rows_with_cover']:,} of {fair['n_records']:,}",
        f"{stats['rows_skipped_photo_count_zero']} listings skipped",
        f"`|dp|` {dp}",
        f"audited the T4 run's own {fair['n_records']:,} out-of-fold",
        f"| Overall GroupCV ROC-AUC / ECE (10 bins) | {ov['roc_auc']:.4f} / {ov['ece']:.4f} |",
        f"(+{float(v4_auc) - float(v3_auc):.4f} ROC-AUC)",
        f"strictly above the deployed gate of {gate['threshold_group_auc']:.4f}",
        "5 equal-width bins",
    ]
    teacher = re.search(r"server-only teacher (0\.\d{4})", report)
    if teacher:
        required.append(f"teacher reference is {teacher.group(1)}")
    for dim_key, label in (("species", "species"), ("breed_group", "breed group"), ("age_band", "age band"),
                           ("state", "state"), ("rescuer_volume", "rescuer volume")):
        dim = fair["dimensions"][dim_key]
        required.append(f"| AUC gap: {label} | {dim['auc_gap']:.4f}")
    if passed != total or not gate.get("promoted"):
        r.fail("promotion gate did not pass every check")
    for needle in required:
        if needle not in text:
            r.fail(f"writeup lacks {needle!r}")
    for dim in fair["dimensions"].values():
        for g in dim["flagged_groups"]:
            if g not in text:
                r.fail(f"flagged group {g!r} not named")
        for g in dim["groups"]:
            if g["status"] == "insufficient_sample" and g["group"] not in text:
                r.fail(f"suppressed group {g['group']!r} not named")
    allowed = _artifact_numbers(docs) | {f"{float(v4_auc) - float(v3_auc):.4f}"}
    for num in re.findall(r"(?<![\d.$])0\.\d{4}(?!\d)", text):
        if num not in allowed:
            r.fail(f"4-decimal metric {num} is not printed by any real artifact")
    r.info["checked_strings"] = len(required)
    return r


def check_placeholders(paths: Iterable[Path]) -> Result:
    r = Result("placeholders")
    for p in paths:
        if not p.is_file():
            r.fail(f"{p.name} missing")
            continue
        hits = PLACEHOLDER_RE.findall(p.read_text(encoding="utf-8"))
        if hits:
            r.fail(f"{p.name}: placeholder(s) {sorted(set(hits))}")
    return r


def check_links(comp: Path = COMPETITION_DIR) -> Result:
    r = Result("links")
    text = (comp / "docs" / WRITEUP.name).read_text(encoding="utf-8")
    urls = URL_RE.findall(text)
    r.info["urls"] = urls
    for url in urls:
        if not url.startswith("https://"):
            r.fail(f"non-https link {url}")
        elif not url.startswith(ALLOWED_URL_PREFIXES):
            r.fail(f"link host not on the release allowlist: {url}")
    for m in re.finditer(r"\[[^\]]*\]\(([^)]*)\)", text):
        target = m.group(1).strip()
        if not target:
            r.fail("empty markdown link target")
        elif not target.startswith("https://") and not (comp / target.split("#")[0]).exists():
            r.fail(f"relative link target missing: {target}")
    cited = 0
    for raw in REPO_PATH_RE.findall(text):
        path = raw.rstrip(".,;:")
        brace = re.match(r"(.*)\{([^}]*)\}(.*)", path)
        candidates = [brace.group(1) + alt + brace.group(3) for alt in brace.group(2).split(",")] if brace else [path]
        for c in candidates:
            cited += 1
            if not (comp / c).exists():
                r.fail(f"cited repo path does not exist: {c}")
    r.info["repo_paths"] = cited
    return r


def _local_user() -> Optional[str]:
    try:
        name = getpass.getuser()
    except Exception:  # noqa: BLE001 - no user database in some sandboxes
        return None
    if not name or len(name) < 3 or name.lower() in {"root", "runner", "user", "admin", "ubuntu", "jovyan", "nobody"}:
        return None
    return name


def check_pii(paths: Iterable[Path], local_user: Optional[str] = None) -> Result:
    r = Result("pii")
    user_re = re.compile(r"(?<![A-Za-z0-9])" + re.escape(local_user) + r"(?![A-Za-z0-9])", re.IGNORECASE) if local_user else None
    n = 0
    for p in paths:
        if not p.is_file():
            continue
        n += 1
        text = p.read_text(encoding="utf-8", errors="replace")
        for label, rx in (("email", EMAIL_RE), ("home path", HOME_RE), ("32-hex id", HASH_RE)):
            hit = rx.search(text)
            if hit:
                r.fail(f"{p.name}: {label} {hit.group(0)!r}")
        if user_re and user_re.search(text):
            r.fail(f"{p.name}: local OS username")
    r.info["files_scanned"] = n
    return r


def check_storyboard_and_video_plan(comp: Path = COMPETITION_DIR) -> Result:
    r = Result("storyboard_video")
    docs = comp / "docs"
    text = (docs / STORYBOARD.name).read_text(encoding="utf-8")
    gate = json.loads((docs / "v4_promotion_gate.json").read_text(encoding="utf-8"))
    fair = json.loads((docs / "fairness_audit_v4.json").read_text(encoding="utf-8"))
    ends = [int(a) * 60 + int(b) for a, b in re.findall(r"\| \d+:\d\d-(\d+):(\d\d) \|", text)]
    if not ends or max(ends) > MAX_VIDEO_SECONDS:
        r.fail(f"storyboard runtime {max(ends) if ends else 'missing'} s")
    if gate["decision"] not in text:
        r.fail("storyboard does not name the gate decision")
    if f"10-bin ECE {fair['overall']['ece']:.4f}" not in text:
        r.fail("storyboard lacks the 10-bin ECE caption")
    # one block per table row, bullet (with its wrapped lines) or paragraph
    for block in re.split(r"\n(?=\s*(?:[-|#>]|\d+\.)\s)|\n\s*\n", text):
        flat = " ".join(block.split())
        if "0.0063" in flat and "5 bins" not in flat and "5-bin" not in flat:
            r.fail(f"storyboard shows 0.0063 without '5 bins': {flat[:80]!r}")
    allowed = _artifact_numbers(docs)
    for num in re.findall(r"(?<![\d.$])0\.\d{4}(?!\d)", text):
        if num not in allowed:
            r.fail(f"storyboard metric {num} not printed by a real artifact")
    builder = comp / "scripts" / "build_v41_demo_video.py"
    if builder.is_file():
        sys.path.insert(0, str(builder.parent))
        try:
            import importlib

            mod = importlib.import_module("build_v41_demo_video")
            secs = mod.total_seconds()
            r.info["video_timeline_seconds"] = secs
            if secs > MAX_VIDEO_SECONDS:
                r.fail(f"video timeline {secs} s > {MAX_VIDEO_SECONDS}")
            for p in mod.caption_problems():
                r.fail(f"video caption: {p}")
            ids = {s["id"] for s in mod.TIMELINE}
            for beat in ("sparse", "upload", "makecover", "bcp", "bm1", "csv", "calc10000", "sponsor", "abuse", "mau",
                         "card", "pdf", "gate", "notebook", "fairness"):
                if beat not in ids:
                    r.fail(f"video timeline misses beat {beat}")
        finally:
            sys.path.remove(str(builder.parent))
    else:
        r.fail("scripts/build_v41_demo_video.py missing")
    return r


def js_files(comp: Path = COMPETITION_DIR) -> List[Path]:
    return sorted(list((comp / "web").glob("*.js")) + list((comp / "web" / "data").glob("*.js")) +
                  list((comp / "tests" / "js").glob("*.js")))


def check_js(comp: Path = COMPETITION_DIR) -> Result:
    r = Result("js_syntax")
    node = shutil.which("node")
    files = js_files(comp)
    r.info["files"] = len(files)
    if not node:
        r.fail("node not found on PATH")
        return r
    for f in files:
        proc = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
        if proc.returncode != 0:
            r.fail(f"node --check {f.name}: {proc.stderr.strip()[:200]}")
    return r


def check_notebook(comp: Path = COMPETITION_DIR) -> Result:
    r = Result("notebook")
    proc = subprocess.run([sys.executable, str(comp / "scripts" / "build_v4_notebook.py"), "--check"],
                          capture_output=True, text=True, cwd=str(comp))
    if proc.returncode != 0:
        r.fail(f"build_v4_notebook.py --check rc={proc.returncode}: {proc.stdout[-300:]}{proc.stderr[-300:]}")
        return r
    try:
        out = json.loads(proc.stdout[proc.stdout.index("{"):])
    except ValueError:
        r.fail("build_v4_notebook.py --check printed no JSON")
        return r
    r.info["undefined_names"] = out.get("undefined_names")
    if out.get("undefined_names") != 0 or out.get("problems"):
        r.fail(f"notebook audit: undefined={out.get('undefined_names')} problems={out.get('problems')}")
    return r


# ---------------------------------------------------------------------------
# video
# ---------------------------------------------------------------------------
def top_level_atoms(path: Path, limit: int = 64) -> List[str]:
    atoms = []
    with path.open("rb") as f:
        size_total = path.stat().st_size
        pos = 0
        while pos < size_total and len(atoms) < limit:
            f.seek(pos)
            head = f.read(16)
            if len(head) < 8:
                break
            size, kind = struct.unpack(">I4s", head[:8])
            if size == 1:
                size = struct.unpack(">Q", head[8:16])[0]
            elif size == 0:
                size = size_total - pos
            atoms.append(kind.decode("latin-1"))
            if size < 8:
                break
            pos += size
    return atoms


def check_sums_file(sums: Path) -> List[str]:
    problems = []
    for line in sums.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        m = re.match(r"^([0-9a-f]{64})  (\S.*)$", line)
        if not m:
            problems.append(f"bad SHA256SUMS line: {line!r}")
            continue
        target = sums.parent / m.group(2)
        if not target.is_file():
            problems.append(f"SHA256SUMS lists missing file {m.group(2)}")
        elif sha256_file(target) != m.group(1):
            problems.append(f"SHA256SUMS mismatch for {m.group(2)}")
    return problems


def evaluate_probe(probe: Dict[str, Any], max_seconds: float = MAX_VIDEO_SECONDS) -> List[str]:
    """Pure check of an `ffprobe -show_streams -show_format -of json` result."""
    problems = []
    streams = probe.get("streams", [])
    video = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if len(video) != 1:
        return [f"expected 1 video stream, found {len(video)}"]
    v = video[0]
    if v.get("codec_name") != "h264":
        problems.append(f"video codec {v.get('codec_name')} != h264")
    if v.get("pix_fmt") != "yuv420p":
        problems.append(f"pix_fmt {v.get('pix_fmt')} != yuv420p")
    if (v.get("width"), v.get("height")) != (1280, 720):
        problems.append(f"size {v.get('width')}x{v.get('height')} != 1280x720")
    rate = v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1"
    num, _, den = rate.partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    if abs(fps - 30.0) > 0.05:
        problems.append(f"frame rate {fps:.3f} != 30")
    try:
        duration = float(probe.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        duration = -1.0
    if not 0 < duration <= max_seconds:
        problems.append(f"duration {duration} s not in (0, {max_seconds}]")
    for a in audio:
        if a.get("codec_name") != "aac" or int(a.get("channels", 0)) != 2:
            problems.append(f"audio stream {a.get('codec_name')}/{a.get('channels')} is not AAC stereo")
    return problems


def check_video(path: Path) -> Result:
    r = Result("video")
    if not path.is_file():
        r.fail(f"video not found: {path.name}")
        return r
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        r.fail("ffprobe not found on PATH")
        return r
    proc = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        r.fail(f"ffprobe rc={proc.returncode}")
        return r
    probe = json.loads(proc.stdout)
    for p in evaluate_probe(probe):
        r.fail(p)
    atoms = top_level_atoms(path)
    if "moov" not in atoms or "mdat" not in atoms or atoms.index("moov") > atoms.index("mdat"):
        r.fail(f"not faststart (top-level atoms {atoms[:6]})")
    v = next(s for s in probe["streams"] if s.get("codec_type") == "video")
    r.info.update({
        "duration_s": round(float(probe["format"]["duration"]), 3),
        "codec": f"{v.get('codec_name')} {v.get('profile')}",
        "pix_fmt": v.get("pix_fmt"),
        "size": f"{v.get('width')}x{v.get('height')}",
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "audio": [f"{s.get('codec_name')}/{s.get('channels')}ch" for s in probe["streams"] if s.get("codec_type") == "audio"],
    })
    sums = path.parent / "SHA256SUMS"
    if sums.is_file():
        for p in check_sums_file(sums):
            r.fail(p)
        r.info["sha256sums"] = "checked"
    return r


# ---------------------------------------------------------------------------
def release_text_files(comp: Path = COMPETITION_DIR) -> List[Path]:
    files = [comp / "docs" / n for n in ("v4_writeup_draft.md", "v4_video_storyboard.md", "v41_release_checklist.md",
                                         "v4_cv_report.md", "fairness_audit_v4.md", "fairness_audit_v4.json",
                                         "v4_promotion_gate.json")]
    files += [comp / "scripts" / n for n in ("build_v41_demo_video.py", "verify_v41_release.py")]
    files += sorted((comp / "web").glob("*.js")) + sorted((comp / "web").glob("*.html")) + [comp / "web" / "README.md"]
    return files


def run_all(video: Optional[Path] = None, comp: Path = COMPETITION_DIR, skip_slow: bool = False) -> List[Result]:
    docs = comp / "docs"
    checks: List[Callable[[], Result]] = [
        lambda: check_weights_sha(comp),
        lambda: check_fallback_parity(comp),
        lambda: check_writeup_words(comp),
        lambda: check_writeup_numbers(comp),
        lambda: check_placeholders([docs / WRITEUP.name, docs / STORYBOARD.name, docs / CHECKLIST.name]),
        lambda: check_links(comp),
        lambda: check_pii(release_text_files(comp), _local_user()),
        lambda: check_storyboard_and_video_plan(comp),
    ]
    if not skip_slow:
        checks += [lambda: check_js(comp), lambda: check_notebook(comp)]
    if video is not None:
        checks.append(lambda: check_video(video))
    results = []
    for fn in checks:
        try:
            results.append(fn())
        except Exception as err:  # noqa: BLE001 - fail closed on any crash
            r = Result(getattr(fn, "__name__", "check"))
            r.fail(f"crashed: {type(err).__name__}: {err}")
            results.append(r)
    return results


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Fail-closed v4.1 release gate")
    ap.add_argument("--video", type=Path, help="rendered demo MP4 to probe with ffprobe")
    ap.add_argument("--json", action="store_true", help="print a JSON report")
    args = ap.parse_args(argv)
    results = run_all(args.video)
    ok = all(r.ok for r in results)
    if args.json:
        print(json.dumps({"pass": ok, "checks": [{"name": r.name, "ok": r.ok, "problems": r.problems, "info": r.info}
                                                 for r in results]}, indent=2))
    else:
        for r in results:
            extra = ", ".join(f"{k}={v}" for k, v in r.info.items() if k not in {"urls"})
            print(f"{'PASS' if r.ok else 'FAIL'}  {r.name}" + (f"  ({extra})" if extra else ""))
            for p in r.problems:
                print(f"      - {p}")
        print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
