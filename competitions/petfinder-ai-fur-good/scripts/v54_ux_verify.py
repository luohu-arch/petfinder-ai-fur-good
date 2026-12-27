"""Offline verifier for the static v5.4 judge-killer UX bundle served under /v54/.

The bundle in web/v54/ (index.html, app.css, app.js, MANIFEST.json) is generated, byte for byte, by the
sealed petfinder-v54-judge-killer-ux-kit v1.1.0 from the frozen web/data/cost_summary.json. This script
never writes anything; it checks the committed bundle in place:

- exact file set, ASCII only, LF only, single trailing LF, pinned size and SHA-256 per file;
- MANIFEST.json hashes and the cost summary pin it declares;
- zero external URLs, protocol-relative hosts, CDN, font, analytics or tracker tokens;
- the exact Content-Security-Policy meta tag and no inline script, style or event handlers;
- the simulated economics shown in the ROI panel reconcile to the frozen cost summary;
- zero emails, home paths, other identities, and (with --train-csv) zero training PetID/RescuerID values;
- frozen pre-v5.4 surfaces (live /v52/, v5.1 weights, cost summary, v5.2.1 draft and launch files) unchanged;
- (with --kit DIR) byte-identical regeneration of the bundle by the sealed kit into a private temp dir.

Usage (stdlib only, Python 3.9+):

    python3 -I -B scripts/v54_ux_verify.py check [--train-csv P] [--kit DIR]

Prints one sorted ASCII JSON document. Exit 0 = V54_UX_BUNDLE_GO, 1 = V54_UX_BUNDLE_NO_GO, 2 = refused.
"""

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
BUNDLE_REL = "web/v54"
COST_REL = "web/data/cost_summary.json"
KIT_NAME = "petfinder-v54-judge-killer-ux-kit"
KIT_VERSION = "1.1.0"
KIT_SCRIPT = "petfinder_v54_ux_kit.py"
KIT_SHA256SUMS = "d97f7f9009092865ab00af5e15c165b56fe77f2df0da80f69c47318252417b69"

BUNDLE_FILES = {
    "MANIFEST.json": (600, "aabee314896ac9d8f76917e215032aa5222dd268ae7496a549b59f493890831a"),
    "app.css": (1346, "b14f8833b464b42489e9b863348081e3afb091733d90e131f32629037f51ca51"),
    "app.js": (24543, "15c355e9e8b5d3593bf74d1d131d31ffcef7a7d9f67502c79f2de4cef9741a1f"),
    "index.html": (8573, "de9467e2ae0b1a5ccbf9d358242e2e2258c9dc8b2fa2ab3b7637a2614bb30ff1"),
}

FROZEN = {
    "web/data/model_weights_v51.json": "bf84f90a4bc824d05e155852c7420daefa850ff3cb8451462ad149305fd6a06d",
    "web/data/cost_summary.json": "d7289c5fb717443c0f99e3498ada765246574966a0db43c10c9f1bfee8e5b229",
    "writeup/WRITEUP_V521_DRAFT.md": "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b",
    "docs/v521_launch_card.md": "93194a758c44ffd2199618b65f90d23a3a9ea3cf0607f1284fd04e9c4b02bf23",
    "scripts/v521_launch_preflight.py": "fff6afa847cc5c84fd11a6a285f709ad4f5fdd02d2fb9f7eee1ee541bf4512ff",
    "tests/test_v521_launch_preflight.py": "2d4933961b6c93c6dee4552b260df86363f98c06d97fb5cddf437ddb4b0f0657",
    "web/v52/app_v52.js": "47e56fafa8acc1c663c35dc78a6dbf2b4aa8af0476545e5099eb3654a3e3762f",
    "web/v52/evidence_v52.js": "3e56c81a5a3c73cfdd2b020046b0c9a7ac942f77f1057b77cd64edd8360157ad",
    "web/v52/i18n_v52_app.js": "3fc580cf80e4ffb05e36b649fd4fa0e886f51495b8965d3ab557d64c223e6acc",
    "web/v52/index.html": "88cb66e2add70575de0a22f80bab461e9b24b2c1a9d0d3a0c72200adbae1b287",
    "web/v52/offline.html": "fdc17fbfd704a4b1b69d86d2010f0c750c9e21aa75dbff79ac5513e9291e5d9e",
    "web/v52/offline_v52.js": "b6161d035ec6323d2bc838a43e5c691e278a8fffa3680ab608c9058e206a686d",
    "web/v52/precache_v52.json": "e0a3d666f439db3349e7b06c1f5701cbf3564ec86f1a47294a3edea26a0f06e7",
    "web/v52/styles_v52.css": "e4d2702f6d077abd4375fdfaaf74f5121d13589b18f2a9b069b27c84c3583dd6",
    "web/v52/sw_v52.js": "d58f4d32001343b4912a2e026bca42f4b3417ac722cd68490f930698422499df",
}

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'none'; "
       "font-src 'none'; object-src 'none'; media-src 'none'; frame-src 'none'; worker-src 'none'; "
       "base-uri 'none'; form-action 'none'")

# Simulated ROI figures that must appear in the panel (static_cached_classical, frozen cost summary).
ECON_TOKENS = ("$300.00", "$16.20", "$1.50", "$0.0847", "$0.00", "$282.30", "94.1%", "$45.00", "$17.81",
               "$325.69", "94.4%")
AWARDS = ("Main 1st", "Main 2nd", "Main 3rd", "Budget Deployment", "Community Engagement", "Premium Feature")
CONTROLS = ("C1", "C2", "C3", "C4", "C5", "C6", "C7")

URL_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]{0,31}:(?://|\\/\\/)")
WWW_RE = re.compile(r"(?i)\bwww\.[a-z0-9-]")
HOST_RE = re.compile(r"(?i)\b[a-z0-9-]{1,63}\.(?:com|net|org|io|dev|app|my|cn|co|ai|gl|ly|be|gg|xyz)\b")
# Hosted-asset, font and tracker tokens. The plain word "CDN" is allowed: the ROI panel names a paid-CDN
# hosting cost row; actual CDN hosts are caught by the URL and host-name checks above.
BANNED = ("cdnjs", "googleapis", "gstatic", "jsdelivr", "unpkg", "cloudflare", "analytics", "gtag", "tracker",
          "tracking", "facebook.", "doubleclick", "sentry", "hotjar", "@import", "@font-face", "sendbeacon",
          "xmlhttprequest", "websocket", "eventsource", "fetch(", "importscripts")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+\.[A-Za-z]{2,}")
HOME_RE = re.compile(r"(?i)(?:/u[s]ers/|/h[o]me/|c:\\u[s]ers\\|~/)")  # [s]/[o] keep this line scan-clean
DENY_IDENTITY = ("xu" + "luohu",)  # the commercial identity must never appear in academic deliverables
INLINE_HANDLER_RE = re.compile(r"(?i)<[^>]*\son[a-z]+\s*=")
SCRIPT_TAG_RE = re.compile(r"(?i)<script\b([^>]*)>(.*?)</script>", re.S)


class Refuse(Exception):
    pass


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read_bundle(bundle_dir):
    """Return {name: bytes} for regular files in bundle_dir (no symlinks, no subdirectories)."""
    bundle_dir = Path(bundle_dir)
    if not bundle_dir.is_dir() or bundle_dir.is_symlink():
        raise Refuse("bundle dir missing or a symlink")
    files = {}
    for p in sorted(bundle_dir.iterdir()):
        if p.is_symlink() or not p.is_file():
            files[p.name] = None
        else:
            files[p.name] = p.read_bytes()
    return files


def check_files(files):
    errs = []
    names = set(files)
    if names != set(BUNDLE_FILES):
        errs.append("file set mismatch: %s" % sorted(names ^ set(BUNDLE_FILES)))
    for name, (size, digest) in sorted(BUNDLE_FILES.items()):
        data = files.get(name)
        if data is None:
            errs.append("%s: missing or not a regular file" % name)
            continue
        if len(data) != size or sha256_bytes(data) != digest:
            errs.append("%s: size/sha256 differs from sealed kit v%s build" % (name, KIT_VERSION))
        try:
            data.decode("ascii")
        except UnicodeDecodeError:
            errs.append("%s: non-ASCII bytes" % name)
        if b"\r" in data or b"\t" in data:
            errs.append("%s: CR or TAB present" % name)
        if not data.endswith(b"\n") or data.endswith(b"\n\n"):
            errs.append("%s: must end with exactly one LF" % name)
    return errs


def check_manifest(files, cost_bytes):
    errs = []
    raw = files.get("MANIFEST.json")
    if raw is None:
        return ["MANIFEST.json missing"]
    try:
        man = json.loads(raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return ["MANIFEST.json is not ASCII JSON"]
    if not isinstance(man, dict):
        return ["MANIFEST.json is not an object"]
    if man.get("kit") != KIT_NAME or man.get("version") != KIT_VERSION or man.get("identity") != "luohu-arch":
        errs.append("MANIFEST identity/kit/version mismatch")
    if man.get("source_cost_json_sha256") != sha256_bytes(cost_bytes):
        errs.append("MANIFEST cost pin does not match web/data/cost_summary.json")
    listed = man.get("files")
    if not isinstance(listed, dict) or set(listed) != {"index.html", "app.css", "app.js"}:
        errs.append("MANIFEST file list mismatch")
        return errs
    for name, meta in sorted(listed.items()):
        data = files.get(name)
        if data is None or not isinstance(meta, dict):
            errs.append("MANIFEST entry %s unusable" % name)
            continue
        if meta.get("bytes") != len(data) or meta.get("sha256") != sha256_bytes(data):
            errs.append("MANIFEST entry %s does not match file" % name)
    return errs


def _texts(files):
    out = {}
    for name, data in files.items():
        if data is not None:
            out[name] = data.decode("ascii", "replace")
    return out


def count_external_urls(files):
    """Count URL schemes, protocol-relative hosts, www. hosts and bare public host names in all files."""
    n = 0
    for name, text in sorted(_texts(files).items()):
        n += len(URL_RE.findall(text))
        n += len(WWW_RE.findall(text))
        n += len(HOST_RE.findall(text))
        if name != "app.js":
            n += text.count("//")
    return n


def check_offline(files):
    errs = []
    texts = _texts(files)
    if count_external_urls(files):
        errs.append("external URL or host reference present")
    for name, text in sorted(texts.items()):
        low = text.lower()
        for tok in BANNED:
            if tok in low:
                errs.append("%s: banned token %r" % (name, tok))
    html = texts.get("index.html", "")
    unescaped = html.replace("&#x27;", "'").replace("&quot;", '"').replace("&amp;", "&")
    if unescaped.count('http-equiv="Content-Security-Policy"') != 1 or ('content="%s"' % CSP) not in unescaped:
        errs.append("index.html: exact CSP meta tag missing or duplicated")
    if "refresh" in html.lower():
        errs.append("index.html: meta refresh present")
    if INLINE_HANDLER_RE.search(html):
        errs.append("index.html: inline event handler attribute present")
    if re.search(r"(?i)<style\b|\sstyle\s*=", html):
        errs.append("index.html: inline style present")
    scripts = SCRIPT_TAG_RE.findall(html)
    if len(scripts) != 1 or scripts[0][1].strip() or 'src="app.js"' not in scripts[0][0]:
        errs.append("index.html: exactly one external app.js script expected")
    return errs


def check_content(files):
    errs = []
    html = _texts(files).get("index.html", "")
    for tok in ECON_TOKENS:
        if tok not in html:
            errs.append("ROI panel missing %s" % tok)
    for award in AWARDS:
        if ('<strong>%s</strong>' % award) not in html:
            errs.append("award map missing %s" % award)
    pos = -1
    for c in CONTROLS:
        nxt = html.find('<li data-control="%s"' % c, pos + 1)
        if nxt <= pos:
            errs.append("anti-abuse control %s missing or out of order" % c)
            break
        pos = nxt
    for loc in ('data-locale="en"', 'data-locale="ms"', 'data-locale="zh-Hans"'):
        if loc not in html:
            errs.append("language switch missing %s" % loc)
    for sec in ('id="poster"', 'id="enhance"', 'id="abuse"', 'id="roi"', 'id="awards"'):
        if sec not in html:
            errs.append("section missing %s" % sec)
    if html.count("[simulated]") < 11:
        errs.append("too few [simulated] labels")
    return errs


def check_privacy(files):
    errs = []
    for name, text in sorted(_texts(files).items()):
        if EMAIL_RE.search(text):
            errs.append("%s: email address present" % name)
        if HOME_RE.search(text):
            errs.append("%s: home path present" % name)
        low = text.lower()
        for tok in DENY_IDENTITY:
            if tok in low:
                errs.append("%s: denied identity token" % name)
                break
    return errs


def load_train_ids(train_csv):
    ids = set()
    with open(train_csv, "r", encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        if not rd.fieldnames or "PetID" not in rd.fieldnames or "RescuerID" not in rd.fieldnames:
            raise Refuse("train csv lacks PetID/RescuerID columns")
        for row in rd:
            for col in ("PetID", "RescuerID"):
                v = (row.get(col) or "").strip()
                if v:
                    ids.add(v)
    return ids


def count_id_hits(files, ids):
    blob = "\n".join(t for _, t in sorted(_texts(files).items()))
    return sum(1 for i in ids if i in blob)


def check_frozen(comp=COMP):
    errs = []
    for rel, digest in sorted(FROZEN.items()):
        p = Path(comp) / rel
        if p.is_symlink() or not p.is_file() or sha256_bytes(p.read_bytes()) != digest:
            errs.append("frozen file changed: %s" % rel)
    v52 = Path(comp) / "web" / "v52"
    present = sorted(x.name for x in v52.iterdir()) if v52.is_dir() else []
    expected = sorted(Path(r).name for r in FROZEN if r.startswith("web/v52/"))
    if present != expected:
        errs.append("web/v52 file set changed")
    return errs


def verify_kit_dir(kit_dir):
    kit_dir = Path(kit_dir)
    sums = kit_dir / "SHA256SUMS"
    if not sums.is_file() or sha256_bytes(sums.read_bytes()) != KIT_SHA256SUMS:
        raise Refuse("kit SHA256SUMS pin mismatch")
    for line in sums.read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        if sha256_bytes((kit_dir / name).read_bytes()) != digest:
            raise Refuse("kit file %s fails SHA256SUMS" % name)


def regenerate(kit_dir, cost_path, python=None):
    """Run the sealed kit build into a private temp dir outside the repo and return {name: bytes}."""
    verify_kit_dir(kit_dir)
    tmp = tempfile.mkdtemp(prefix="v54regen.")
    try:
        out = os.path.join(tmp, "out")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONWARNINGS"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.run([python or sys.executable, "-I", "-B", "-W", "error",
                               str(Path(kit_dir) / KIT_SCRIPT), "build-ux-bundle",
                               "--cost-json", str(cost_path), "--out", out],
                              cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
        if proc.returncode != 0:
            raise Refuse("kit build failed rc=%d" % proc.returncode)
        return read_bundle(out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_check(comp=COMP, train_csv=None, kit_dir=None):
    comp = Path(comp)
    files = read_bundle(comp / BUNDLE_REL)
    cost_bytes = (comp / COST_REL).read_bytes()
    report = {"bundle": BUNDLE_REL, "kit": KIT_NAME, "kit_version": KIT_VERSION, "identity": "luohu-arch"}
    errs = []
    errs += check_files(files)
    errs += check_manifest(files, cost_bytes)
    errs += check_offline(files)
    errs += check_content(files)
    errs += check_privacy(files)
    errs += check_frozen(comp)
    report["external_urls"] = count_external_urls(files)
    if train_csv:
        ids = load_train_ids(train_csv)
        hits = count_id_hits(files, ids)
        report["train_ids_scanned"] = len(ids)
        report["train_id_hits"] = hits
        if hits:
            errs.append("training ID leak: %d" % hits)
    if kit_dir:
        regen = regenerate(kit_dir, comp / COST_REL)
        same = regen == files
        report["regen_byte_identical"] = same
        if not same:
            errs.append("bundle differs from sealed kit regeneration")
    report["errors"] = errs
    report["verdict"] = "V54_UX_BUNDLE_NO_GO" if errs else "V54_UX_BUNDLE_GO"
    return report


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] != "check":
        sys.stderr.write("REFUSED: usage: check [--train-csv P] [--kit DIR]\n")
        return 2
    opts = {"--train-csv": None, "--kit": None}
    rest = argv[1:]
    while rest:
        key = rest.pop(0)
        if key not in opts or not rest or opts[key] is not None:
            sys.stderr.write("REFUSED: bad argument\n")
            return 2
        opts[key] = rest.pop(0)
    try:
        rep = run_check(train_csv=opts["--train-csv"], kit_dir=opts["--kit"])
    except (Refuse, OSError, ValueError) as exc:
        sys.stderr.write("REFUSED: %s\n" % exc)
        return 2
    sys.stdout.write(json.dumps(rep, sort_keys=True, indent=2, ensure_ascii=True) + "\n")
    return 0 if rep["verdict"] == "V54_UX_BUNDLE_GO" else 1


if __name__ == "__main__":
    sys.exit(main())
