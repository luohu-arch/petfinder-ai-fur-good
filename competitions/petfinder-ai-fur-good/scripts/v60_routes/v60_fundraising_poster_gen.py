"""Item 949 (PR2 of the PACK944 v6.0 blueprint): trilingual shelter fundraising poster route generator.

Pure Python 3.9+ standard library, offline, CPU only. It emits the static route /v60_fundraising_poster/
(HTML + vanilla ES2020 JS + CSS + ASCII-escaped JSON string tables + pre-rendered [simulated] SVG samples)
into a caller-chosen, fresh --out-dir. It never touches kaggle-ops or any frozen pack, never runs git and
never opens a network socket. This module also holds the shared safety helpers (pinned no-follow reads,
out-dir refusal, hygiene, ASCII HTML wrapping) that v60_photo_coach_and_bridge_gen.py loads from source.

Modes (deterministic stdout, nothing on stderr when rc=0):
  --emit-manifest            JSON manifest of the route that --build would write (no writes)
  --verify-pins              kaggle-ops HEAD pin and the 6 frozen pack SHA256SUMS pins (read-only)
  --selftest                 in-memory R1..R5, contrast and helper tamper tests
  --build --out-dir DIR      verify pins, refuse unsafe DIR, write DIR/v60_fundraising_poster/
Refusals (pin tamper, symlink, FIFO, unsafe out-dir, rule violation) exit 2 with 0 B on stdout.

C-DEM-1 is carried unchanged: the narrated video stays MP4_HOLD_PENDING_KOKORO and the TTS weights stay
HOLD_KOKORO_WEIGHTS_MISSING (baseline 75/5). Nothing here claims a video exists or that a shelter pilot happened.
"""
import argparse
import hashlib
import json
import math
import os
import re
import stat
import sys

GEN_NAME = "v60_fundraising_poster_gen"
GEN_VERSION = "6.0.0-pr2"
ROUTE = "v60_fundraising_poster"
DEFAULT_REPO = "/Users/luogu/orca/kaggle-ops"
COMP_REL = "competitions/petfinder-ai-fur-good"
HEAD_SHA = "21b4e6ca3415007892d724f8b22401731b91f9c5"
HEAD_REF = "refs/heads/main"
PACK_NAME = "petfinder-v60-trilingual-routes-pack"
SUMS = "SHA256SUMS"
MAX_COL = 119
MAX_READ = 8 * 1024 * 1024
AT = "\x40"
DLT = "<" * 2
SVG_NS = "http://www.w3.org/2000/svg"
CSP = ("default-src 'self'; connect-src 'none'; object-src 'none'; base-uri 'none'; "
       "form-action 'none'")

# frozen PetFinder packs (siblings of this pack): SHA-256 of each SHA256SUMS file
FROZEN_PACKS = (
    ("PACK823", "petfinder-v57-8route-verifier-and-4nit-dryrun-kit",
     "6ed8c73c81b8ca6651026327959951d97b844638651abb63eb125b24fc8802bf"),
    ("PACK837", "petfinder-v57-ff-publish-and-k1k3-readiness-kit",
     "3f909f734b04024a1372883184dfb7c8bbf2a9f5dc49ff70272f2acf01176375"),
    ("PACK847", "petfinder-v58-shelter-poster-and-triage-upgrade",
     "1ec16ddd8acc38e36160724f76a7d7df684455c9aee26a404ff8b88c4e7daf76"),
    ("PACK873", "petfinder-v59-mondrian-triage-and-cv-gain",
     "643cf05f4affe63a6795e591cf0db3cf5ff13d1ae4c51904a36d6efa87cc5ac3"),
    ("PACK908", "petfinder-v59-kaggle-writeup-submission-pack",
     "d70f38f540c9907f8097a07543d7e55f30271a2bf3bd675c0bd2112e56c292ca"),
    ("PACK944", "petfinder-v60-rubric-redteam-blueprint",
     "369285e7bf06911d121fe258fa03b4fdfe1dec67e796f7f28d43ae6b6a22a2cc"),
)

# C-DEM-1 hold strings: preserved verbatim, never removed (blueprint section 5)
C_DEM_1 = {
    "baseline": "75/5",
    "video": "MP4_HOLD_PENDING_KOKORO",
    "weights": "HOLD_KOKORO_WEIGHTS_MISSING",
    "note": "no narrated video exists; no shelter pilot has run; outcomes UNMEASURED_PENDING_PILOT",
}

# ------------------------------------------------------------------ design tokens (blueprint 4.1)
FORMATS = (("whatsapp", 1080, 1080), ("instagram", 1080, 1350), ("xiaohongshu", 1242, 1660),
           ("a4_print", 2480, 3508))
LANGS = ("en", "bm", "zh")
HTML_LANG = {"en": "en", "bm": "ms", "zh": "zh-Hans"}
TOKENS = {
    "space.margin": 60,
    "band.height": 150,
    "type.title": 64,
    "type.name": 40,
    "type.body": 30,
    "type.fine": 22,
    "colour.bg": "#fffaf2",
    "colour.ink": "#222222",
    "colour.fine": "#555555",
    "colour.band": "#2e6b3f",
    "colour.band_text": "#ffffff",
    "goal.bar_w": 960,
    "goal.bar_h": 36,
    "qr.size": 240,
}
BASE_W = 1080
FINE_MIN = 22
# v5.8 tier colours [C56] that must never reach a public poster. The v5.8 STANDARD colour equals the
# neutral brand band #2e6b3f; v6.0 uses that band on every poster regardless of any queue state, so it
# carries no queue signal and is not in this refusal list (documented in the runbook).
TIER_COLOURS = ("#b3261e", "#b35c00")

# ------------------------------------------------------------------ content rules R1..R4
TIER_WORDS = (
    "critical", "high", "standard", "urgent", "urgency", "priority", "last chance", "euthanasia",
    "euthanise", "euthanize", "tinggi", "kritikal", "keutamaan", "segera", "mendesak", "peluang terakhir",
    "\u7d27\u6025", "\u4f18\u5148", "\u5371\u6025", "\u6700\u540e\u673a\u4f1a", "\u5b89\u4e50\u6b7b",
)
WAIT_WORDS = (
    "wait", "waiting", "adopted within", "adoption speed", "predict", "predicted", "prediction",
    "interval", "menunggu", "tunggu", "selang", "ramalan", "\u7b49\u5f85", "\u7b49\u5019", "\u9884\u6d4b",
)
WAIT_PATTERNS = (
    "[0-9]+\\s*(?:day|days|hari|week|weeks|minggu|month|months|bulan)(?![a-z])",
    "[0-9]+\\s*(?:\u5929|\u5468|\u4e2a\u6708)",
)
PAY_WORDS = (
    "bank", "account", "akaun", "acct", "iban", "swift", "paypal", "duitnow", "touch n go", "tng",
    "maybank", "cimb", "payment", "bayaran", "bayar", "transfer", "pindahan", "whatsapp me", "call",
    "hubungi", "\u94f6\u884c", "\u8d26\u53f7", "\u8d26\u6237", "\u5e10\u53f7", "\u8f6c\u8d26",
    "\u4ed8\u6b3e", "\u6c47\u6b3e",
)
URL_PATTERNS = (
    "://",
    "www\\.",
    "(?:^|[^a-z])https?(?![a-z])",
    "[a-z0-9-]+\\.(?:com|my|org|net|io|co|gov|edu|info|biz|link|ly|me)(?![a-z0-9])",
)
PHONE_PATTERN = "[0-9](?:[\\s().+-]*[0-9]){6,}"
GOAL_MIN, GOAL_MAX = 1, 100000
MAX_NAME = 40
SAMPLE_NAME = "[simulated] Example Shelter"
SAMPLE_GOAL = 5000

SAFETY = {
    "en": "Donate only through the shelter's official channel and verify in person.",
    "bm": "Derma hanya melalui saluran rasmi pusat perlindungan dan sahkan secara bersemuka.",
    "zh": "\u53ea\u7ecf\u6536\u5bb9\u6240\u5b98\u65b9\u6e20\u9053\u6350\u6b3e\uff0c\u5e76\u5f53\u9762\u6838\u5b9e",
}
STRINGS = {
    "en": {
        "title": "Help us care for rescued pets",
        "body": "Your gift helps with food, vaccines and vet care.",
        "goal_label": "Fundraising goal",
        "goal_none": "Every gift helps.",
        "safety": SAFETY["en"],
        "qr_label": "QR placeholder: encodes nothing",
        "fine": "Made offline on this device; nothing was uploaded.",
    },
    "bm": {
        "title": "Bantu kami menjaga haiwan yang diselamatkan",
        "body": "Sumbangan anda membantu makanan, vaksin dan rawatan veterinar.",
        "goal_label": "Sasaran kutipan dana",
        "goal_none": "Setiap sumbangan membantu.",
        "safety": SAFETY["bm"],
        "qr_label": "Ruang QR: tiada kandungan",
        "fine": "Dibuat di luar talian pada peranti ini; tiada apa dimuat naik.",
    },
    "zh": {
        "title": "\u5e2e\u52a9\u6211\u4eec\u7167\u987e\u83b7\u6551\u7684\u5ba0\u7269",
        "body": "\u60a8\u7684\u6350\u52a9\u7528\u4e8e\u98df\u7269\u3001\u75ab\u82d7\u548c\u517d\u533b\u62a4\u7406",
        "goal_label": "\u7b79\u6b3e\u76ee\u6807",
        "goal_none": "\u6bcf\u4e00\u4efd\u5fc3\u610f\u90fd\u6709\u5e2e\u52a9",
        "safety": SAFETY["zh"],
        "qr_label": "\u4e8c\u7ef4\u7801\u5360\u4f4d\uff1a\u4e0d\u542b\u4efb\u4f55\u5185\u5bb9",
        "fine": "\u5728\u672c\u8bbe\u5907\u79bb\u7ebf\u5236\u4f5c\uff0c\u672a\u4e0a\u4f20\u4efb\u4f55\u5185\u5bb9",
    },
}
REQUIRED_KEYS = ("body", "fine", "goal_label", "goal_none", "qr_label", "safety", "title")
ENTRY_FIELDS = ("key", "review_status", "reviewer_initials", "text")
EN_STATUS = "EN_SOURCE"
NNR = "NEEDS_NATIVE_REVIEW"
# English words that betray an EN fallback inside a BM card (catches the v5.8 "(synthetic)" leak [C55])
EN_LEAK_WORDS = (
    "the", "and", "only", "official", "donate", "verify", "goal", "help", "helps", "gift", "shelter",
    "nothing", "synthetic", "offline", "placeholder", "channel", "person", "your", "every", "made",
    "device", "uploaded", "encodes", "fundraising", "care", "rescued", "pets",
)
NEUTRAL_TOKENS = ("MYR", "QR", "[simulated]")


class PinError(Exception):
    pass


class Refusal(Exception):
    pass


class RuleError(Exception):
    pass


# ------------------------------------------------------------------ shared byte helpers
def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def safe_read(path, max_bytes=MAX_READ):
    """Read a regular file without following symlinks and without blocking on FIFOs (lstat + O_NOFOLLOW
    + O_NONBLOCK + fstat identity re-check). Raises PinError on anything unusual."""
    try:
        st = os.lstat(path)
    except OSError:
        raise PinError("missing: " + os.path.basename(path))
    if stat.S_ISLNK(st.st_mode):
        raise PinError("symlink refused: " + os.path.basename(path))
    if not stat.S_ISREG(st.st_mode):
        raise PinError("not a regular file: " + os.path.basename(path))
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        raise PinError("open refused: " + os.path.basename(path))
    try:
        st2 = os.fstat(fd)
        if not stat.S_ISREG(st2.st_mode) or (st2.st_dev, st2.st_ino) != (st.st_dev, st.st_ino):
            raise PinError("file changed during open: " + os.path.basename(path))
        chunks, total = [], 0
        while True:
            chunk = os.read(fd, 1048576)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise PinError("file too large: " + os.path.basename(path))
            chunks.append(chunk)
    finally:
        os.close(fd)
    return b"".join(chunks)


def safe_read_pinned(path, sha256_hex, max_bytes=MAX_READ):
    data = safe_read(path, max_bytes)
    if sha256_bytes(data) != sha256_hex:
        raise PinError("SHA-256 pin mismatch: " + os.path.basename(path))
    return data


def read_head(repo):
    """Resolve kaggle-ops HEAD from .git files (no git subprocess, no lock files)."""
    git_dir = os.path.join(repo, ".git")
    head = safe_read(os.path.join(git_dir, "HEAD"), 4096).decode("ascii", "replace").strip()
    if not head.startswith("ref: "):
        return ("DETACHED", head)
    ref = head[5:]
    if ".." in ref.split("/"):
        raise PinError("bad HEAD ref")
    loose = os.path.join(git_dir, *ref.split("/"))
    if os.path.lexists(loose):
        return (ref, safe_read(loose, 4096).decode("ascii", "replace").strip())
    packed = os.path.join(git_dir, "packed-refs")
    if os.path.lexists(packed):
        for line in safe_read(packed).decode("ascii", "replace").splitlines():
            parts = line.split(" ")
            if len(parts) == 2 and parts[1] == ref and not line.startswith(("#", "^")):
                return (ref, parts[0])
    raise PinError("HEAD ref not resolvable")


def verify_head(repo):
    ref, sha = read_head(repo)
    if ref != HEAD_REF or sha != HEAD_SHA:
        raise PinError("kaggle-ops HEAD pin mismatch")
    return "PIN kaggle-ops HEAD %s %s" % (ref, sha[:12])


def verify_frozen_packs(scratch):
    """Every frozen pack: SHA256SUMS pinned, every listed member re-hashed. Read-only."""
    lines = []
    for label, dname, digest in FROZEN_PACKS:
        pdir = os.path.join(scratch, dname)
        sums = safe_read_pinned(os.path.join(pdir, SUMS), digest).decode("ascii")
        n = 0
        for ln in sums.splitlines():
            want, sep, name = ln.partition("  ")
            if not sep or not name or name.startswith("/") or ".." in name.split("/"):
                raise PinError(label + ": malformed SHA256SUMS line")
            safe_read_pinned(os.path.join(pdir, *name.split("/")), want)
            n += 1
        lines.append("PIN %s SHA256SUMS %s members=%d/%d" % (label, digest[:12], n, n))
    return lines


# ------------------------------------------------------------------ out-dir safety + writes
def protected_roots(repo, scratch, pack_dir):
    """(trees refused at or below, paths refused exactly)."""
    trees = [repo, pack_dir] + [os.path.join(scratch, d) for _, d, _ in FROZEN_PACKS]
    exact = [scratch, os.path.expanduser("~"), "/"]
    return trees, exact


def check_out_dir(out_dir, protected):
    """Refuse an out-dir that exists non-empty, is a symlink or non-directory, has no parent, or sits at
    or under a protected tree (repo, this pack, frozen packs) or is exactly SCRATCH, HOME or /.
    Never creates anything."""
    if not out_dir:
        raise Refusal("empty --out-dir")
    p = os.path.abspath(out_dir)
    if os.path.lexists(p):
        st = os.lstat(p)
        if stat.S_ISLNK(st.st_mode):
            raise Refusal("out-dir is a symlink")
        if not stat.S_ISDIR(st.st_mode):
            raise Refusal("out-dir exists and is not a directory")
        if os.listdir(p):
            raise Refusal("out-dir exists and is not empty")
    parent = os.path.dirname(p)
    if not os.path.isdir(parent):
        raise Refusal("out-dir parent missing")
    real = os.path.join(os.path.realpath(parent), os.path.basename(p))
    trees, exact = protected
    for root in trees:
        rr = os.path.realpath(root)
        if real == rr or real.startswith(rr.rstrip(os.sep) + os.sep):
            raise Refusal("out-dir is inside a protected tree")
    for root in exact:
        if real == os.path.realpath(root):
            raise Refusal("out-dir is a protected path")
    return real


def write_tree(out_real, files):
    """Create out_real (if absent) and write every rel path with O_EXCL|O_NOFOLLOW; LF bytes as given."""
    if not os.path.lexists(out_real):
        os.mkdir(out_real, 0o755)
    made = set()
    for rel in sorted(files):
        parts = rel.split("/")
        cur = out_real
        for d in parts[:-1]:
            cur = os.path.join(cur, d)
            if cur not in made and not os.path.lexists(cur):
                os.mkdir(cur, 0o755)
            made.add(cur)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(os.path.join(out_real, *parts), flags, 0o644)
        try:
            view = memoryview(files[rel])
            while view:
                n = os.write(fd, view)
                view = view[n:]
        finally:
            os.close(fd)


def manifest_lines(files):
    lines = ["%s  %s" % (sha256_bytes(files[rel]), rel) for rel in sorted(files)]
    tree = sha256_bytes(("\n".join(lines) + "\n").encode("ascii"))
    return lines, tree


# ------------------------------------------------------------------ hygiene
def hygiene_errors(name, data, generated=False):
    """Pure ASCII, LF only, exactly one trailing LF, no TAB, no at-sign (generated print.css may hold
    only the CSS page rule), no double less-than, max_col <= 119."""
    errs = []
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return [name + ": non-ASCII bytes"]
    if "\r" in text:
        errs.append(name + ": CR byte")
    if not text.endswith("\n") or text.endswith("\n\n"):
        errs.append(name + ": must end with exactly one LF")
    if "\t" in text:
        errs.append(name + ": TAB byte")
    at_text = text
    if generated and name.endswith("print.css"):
        at_text = text.replace(AT + "page {", "", 1)
    if AT in at_text:
        errs.append(name + ": at-sign")
    if DLT in text:
        errs.append(name + ": double less-than")
    width = max(len(ln) for ln in text.split("\n"))
    if width > MAX_COL:
        errs.append(name + ": max_col %d > %d" % (width, MAX_COL))
    return errs


def max_col(data):
    return max(len(ln) for ln in data.decode("ascii", "replace").split("\n"))


# ------------------------------------------------------------------ ASCII HTML / XML text helpers
def esc(s):
    """Escape for HTML/XML text and attributes; every non-ASCII code point becomes a numeric reference."""
    out = []
    for ch in s:
        o = ord(ch)
        if ch == "&":
            out.append("&amp;")
        elif ch == "<":
            out.append("&lt;")
        elif ch == ">":
            out.append("&gt;")
        elif ch == '"':
            out.append("&quot;")
        elif ch == "'":
            out.append("&#x27;")
        elif o > 126 or o < 32:
            out.append("&#x%x;" % o)
        else:
            out.append(ch)
    return "".join(out)


_ATOM = re.compile(r"<span class=\"fig\"[^>]*>[^<]*</span>|<[^>]*>|&#x[0-9a-f]+;|&[a-z]+;|.", re.S)


def wrap_markup(markup, width=110, first_used=0):
    """Wrap already-escaped markup into lines of at most `width` columns. Breaks at a space (newline,
    which collapses like the space) or, inside long unspaced runs such as Chinese numeric references,
    with an empty comment that spans the line break so no whitespace is introduced."""
    atoms = _ATOM.findall(markup)
    lines, cur, used, last_space = [], [], first_used, -1
    budget = width - 4
    for atom in atoms:
        if used + len(atom) > budget and cur:
            if last_space >= 0:
                head, tail = cur[:last_space], cur[last_space + 1:]
                lines.append("".join(head))
                cur = tail
            else:
                lines.append("".join(cur) + "<!--")
                cur = ["-->"]
            used = sum(len(a) for a in cur)
            last_space = -1
            for i, a in enumerate(cur):
                if a == " ":
                    last_space = i
        if atom == " ":
            last_space = len(cur)
        cur.append(atom)
        used += len(atom)
    lines.append("".join(cur))
    return "\n".join(lines)


def js_string(s, indent="  ", width=100):
    """JS string literal, ASCII only (\\u escapes), split into concatenated chunks under `width`."""
    lit = json.dumps(s, ensure_ascii=True)[1:-1]
    parts, cur = [], ""
    i = 0
    while i < len(lit):
        step = 6 if lit.startswith("\\u", i) else (2 if lit[i] == "\\" else 1)
        if len(cur) + step > width:
            parts.append(cur)
            cur = ""
        cur += lit[i:i + step]
        i += step
    parts.append(cur)
    return (" +\n" + indent).join('"%s"' % p for p in parts)


# ------------------------------------------------------------------ R1..R5 checks
def _casefold(s):
    return s.casefold()


def has_word(text, word):
    t = _casefold(text)
    if re.match(r"^[a-z][a-z .']*$", word):
        return re.search(r"(?:^|[^a-z0-9])" + re.escape(word) + r"(?:$|[^a-z0-9])", t) is not None
    return word in t


def r1_errors(text):
    return ["R1 tier/urgency word: " + w for w in TIER_WORDS if has_word(text, w)]


def r2_errors(text):
    errs = ["R2 wait/prediction word: " + w for w in WAIT_WORDS if has_word(text, w)]
    t = _casefold(text)
    errs.extend("R2 wait-time interval" for p in WAIT_PATTERNS if re.search(p, t))
    return errs


def r3_text_errors(text):
    t = _casefold(text)
    errs = ["R3 payment/contact word: " + w for w in PAY_WORDS if has_word(text, w)]
    errs.extend("R3 URL" for p in URL_PATTERNS if re.search(p, t))
    if AT in t:
        errs.append("R3 email address")
    if re.search(PHONE_PATTERN, t):
        errs.append("R3 phone or account number")
    return errs


def validate_goal(raw):
    """Optional MYR goal: '' -> None, else a plain integer 1..100000 (no sign, separators or zeros)."""
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str) or not re.match(r"^[1-9][0-9]{0,5}$", raw):
        raise RuleError("R3 goal must be a whole number 1 to 100,000")
    goal = int(raw)
    if not GOAL_MIN <= goal <= GOAL_MAX:
        raise RuleError("R3 goal out of range")
    return goal


def validate_name(name):
    if not isinstance(name, str) or not name.strip():
        raise RuleError("name is empty")
    if len(name) > MAX_NAME:
        raise RuleError("name longer than 40 characters")
    if any(ord(c) < 32 or 0x7f <= ord(c) < 0xa0 for c in name):
        raise RuleError("control character in name")
    errs = r1_errors(name) + r2_errors(name) + r3_text_errors(name)
    if errs:
        raise RuleError(errs[0])
    return name


def fmt_myr(goal):
    return "MYR " + "{:,}".format(goal)


def contrast_ratio(fg, bg):
    def lum(h):
        h = h.lstrip("#")
        out = []
        for i in (0, 2, 4):
            c = int(h[i:i + 2], 16) / 255.0
            out.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]
    a, b = lum(fg), lum(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def text_pairs(tokens):
    return (("title", tokens["colour.ink"], tokens["colour.bg"], tokens["type.title"]),
            ("body", tokens["colour.ink"], tokens["colour.bg"], tokens["type.body"]),
            ("fine", tokens["colour.fine"], tokens["colour.bg"], tokens["type.fine"]),
            ("band", tokens["colour.band_text"], tokens["colour.band"], tokens["type.name"]))


def contrast_errors(tokens):
    """WCAG AA: 4.5:1 for text under 24 px, 3:1 for large text; fine print never below 22 px; the band is
    never a tier colour."""
    errs = []
    for name, fg, bg, size in text_pairs(tokens):
        need = 4.5 if size < 24 else 3.0
        r = contrast_ratio(fg, bg)
        if r < need:
            errs.append("contrast %s %.2f < %.1f" % (name, r, need))
    if tokens["type.fine"] < FINE_MIN:
        errs.append("fine print below 22 px")
    if tokens["colour.band"].lower() in TIER_COLOURS:
        errs.append("R1 band uses a tier colour")
    return errs


def table_entries(lang):
    status = EN_STATUS if lang == "en" else NNR
    return [{"key": k, "review_status": status, "reviewer_initials": "", "text": STRINGS[lang][k]}
            for k in REQUIRED_KEYS]


def table_bytes(entries):
    return (json.dumps(entries, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


def _strip_neutral(text):
    for tok in NEUTRAL_TOKENS:
        text = text.replace(tok, " ")
    return text


def table_errors(tables, required=REQUIRED_KEYS, fixed_key="safety", fixed=None):
    """R4 + R5 over {lang: [entry, ...]} as parsed from the per-language JSON files. `fixed` maps each
    language to the exact text that `fixed_key` must carry (default: the R4 safety line)."""
    fixed = SAFETY if fixed is None else fixed
    errs = []
    parsed = {}
    for lang in LANGS:
        entries = tables.get(lang)
        if not isinstance(entries, list):
            errs.append("R5 %s: table missing" % lang)
            continue
        seen = {}
        for e in entries:
            if not isinstance(e, dict) or tuple(sorted(e)) != ENTRY_FIELDS:
                errs.append("R5 %s: entry fields must be %s" % (lang, ",".join(ENTRY_FIELDS)))
                continue
            k = e["key"]
            if k in seen:
                errs.append("R5 %s: duplicate key %s" % (lang, k))
            if not isinstance(e["text"], str) or not e["text"].strip():
                errs.append("R5 %s: empty text %s" % (lang, k))
                continue
            seen[k] = e
        for k in required:
            if k not in seen:
                errs.append("R5 %s: missing key %s" % (lang, k))
        for k in sorted(seen):
            if k not in required:
                errs.append("R5 %s: unknown key %s" % (lang, k))
        for k, e in sorted(seen.items()):
            want = EN_STATUS if lang == "en" else NNR
            if e["review_status"] != want or e["reviewer_initials"] != "":
                if not (lang != "en" and e["review_status"] == "NATIVE_REVIEWED"
                        and re.match(r"^[A-Z]{2,4}$", e["reviewer_initials"] or "")):
                    errs.append("R5 %s: bad review_status/initials %s" % (lang, k))
            errs.extend("%s %s.%s" % (x, lang, k) for x in r1_errors(e["text"]) + r2_errors(e["text"]))
        parsed[lang] = seen
    en = parsed.get("en", {})
    for lang in ("bm", "zh"):
        for k, e in sorted(parsed.get(lang, {}).items()):
            t = e["text"]
            if k in en and t.strip() == en[k]["text"].strip():
                errs.append("R5 %s.%s: EN fallback" % (lang, k))
                continue
            core = _strip_neutral(t)
            if lang == "zh" and re.search(r"[A-Za-z]", core):
                errs.append("R5 zh.%s: Latin text (EN fallback)" % k)
            if lang == "bm" and any(has_word(core, w) for w in EN_LEAK_WORDS):
                errs.append("R5 bm.%s: English word (EN fallback)" % k)
    for lang in LANGS:
        s = parsed.get(lang, {}).get(fixed_key)
        if s is not None and s["text"] != fixed[lang]:
            errs.append("R4 %s: fixed %s line changed" % (lang, fixed_key))
    return errs


def table_file_errors(blobs, required=REQUIRED_KEYS, fixed_key="safety", fixed=None):
    """blobs: {lang: bytes of strings/<lang>.json}. ASCII-escaped JSON required, then table_errors."""
    tables, errs = {}, []
    for lang in LANGS:
        data = blobs.get(lang)
        if data is None:
            errs.append("R5 %s: file missing" % lang)
            continue
        try:
            text = data.decode("ascii")
        except UnicodeDecodeError:
            errs.append("R5 %s: not ASCII-escaped" % lang)
            continue
        try:
            tables[lang] = json.loads(text)
        except ValueError:
            errs.append("R5 %s: invalid JSON" % lang)
    return errs + table_errors(tables, required, fixed_key, fixed)


# ------------------------------------------------------------------ layout model (mirrored in poster.js)
def rnd(x):
    return int(math.floor(x + 0.5))


def is_wide(ch):
    return ord(ch) >= 0x2E80


def text_width(s, size):
    w = 0.0
    for ch in s:
        w += size * (1.0 if is_wide(ch) else 0.55)
    return w


def _atoms(text):
    out, cur, sp = [], "", False
    for ch in text:
        if ch == " ":
            if cur:
                out.append((cur, sp))
                cur, sp = "", False
            sp = bool(out)
        elif is_wide(ch):
            if cur:
                out.append((cur, sp))
                cur, sp = "", False
            out.append((ch, sp))
            sp = False
        else:
            cur += ch
    if cur:
        out.append((cur, sp))
    return out


def wrap_text(text, size, max_w):
    lines, line, w = [], "", 0.0
    for tok, sp in _atoms(text):
        tw = text_width(tok, size)
        add = tw + (text_width(" ", size) if (sp and line) else 0.0)
        if line and w + add > max_w:
            lines.append(line)
            line, w = tok, tw
        else:
            line += (" " if (sp and line) else "") + tok
            w += add
    if line:
        lines.append(line)
    for ln in lines:
        if text_width(ln, size) > max_w:
            raise RuleError("text too wide for the poster")
    return lines


def poster_model(fmt, lang, name, goal_raw, tokens=None):
    tk = dict(TOKENS if tokens is None else tokens)
    dims = dict((f, (w, h)) for f, w, h in FORMATS)
    if fmt not in dims or lang not in LANGS:
        raise RuleError("unknown format or language")
    name = validate_name(name)
    goal = validate_goal(goal_raw)
    s_tab = STRINGS[lang]
    W, H = dims[fmt]
    s = W / float(BASE_W)
    m = tk["space.margin"] * s
    maxw = W - 2 * m
    z_title, z_name = rnd(tk["type.title"] * s), rnd(tk["type.name"] * s)
    z_body, z_fine = rnd(tk["type.body"] * s), rnd(tk["type.fine"] * s)
    els = [{"kind": "rect", "x": 0, "y": 0, "w": W, "h": H, "fill": tk["colour.bg"]},
           {"kind": "rect", "x": 0, "y": 0, "w": W, "h": rnd(tk["band.height"] * s), "fill": tk["colour.band"]}]

    def text(x, y, size, fill, weight, t, role):
        els.append({"kind": "text", "x": rnd(x), "y": rnd(y), "size": size, "fill": fill,
                    "weight": weight, "text": t, "role": role})

    if text_width(name, z_name) > maxw:
        raise RuleError("name too wide for the band")
    text(m, 95 * s, z_name, tk["colour.band_text"], 700, name, "name")
    y = (tk["band.height"] + 90) * s
    for ln in wrap_text(s_tab["title"], z_title, maxw):
        text(m, y, z_title, tk["colour.ink"], 700, ln, "title")
        y += z_title * 1.25
    y += 10 * s
    for ln in wrap_text(s_tab["body"], z_body, maxw):
        text(m, y, z_body, tk["colour.ink"], 400, ln, "body")
        y += z_body * 1.4
    y += 20 * s
    goal_line = s_tab["goal_label"] + ": " + fmt_myr(goal) if goal is not None else s_tab["goal_none"]
    for ln in wrap_text(goal_line, z_name, maxw):
        text(m, y, z_name, tk["colour.ink"], 700, ln, "goal")
        y += z_name * 1.25
    if goal is not None:
        els.append({"kind": "rect", "x": rnd(m), "y": rnd(y - 10 * s), "w": rnd(tk["goal.bar_w"] * s),
                    "h": rnd(tk["goal.bar_h"] * s), "fill": "none", "stroke": tk["colour.ink"],
                    "sw": rnd(3 * s)})
        y += (tk["goal.bar_h"] + 10) * s
    qy = y + 20 * s
    q = tk["qr.size"] * s
    els.append({"kind": "rect", "x": rnd(m), "y": rnd(qy), "w": rnd(q), "h": rnd(q), "fill": "#ffffff",
                "stroke": tk["colour.ink"], "sw": rnd(3 * s), "dash": "%d %d" % (rnd(12 * s), rnd(8 * s))})
    lx = m + q + 30 * s
    ly = qy + q / 2.0
    for ln in wrap_text(s_tab["qr_label"], z_fine, W - m - lx):
        text(lx, ly, z_fine, tk["colour.fine"], 400, ln, "qr")
        ly += z_fine * 1.4
    fine = wrap_text(s_tab["fine"], z_fine, maxw)
    safety = wrap_text(s_tab["safety"], z_body, maxw)
    fy = H - m - (len(fine) - 1) * z_fine * 1.4
    sy = fy - z_fine * 1.4 - 20 * s - (len(safety) - 1) * z_body * 1.4
    if qy + q + 20 * s > sy - z_body or ly > sy - z_body:
        raise RuleError("layout overflow")
    for ln in safety:
        text(m, sy, z_body, tk["colour.ink"], 700, ln, "safety")
        sy += z_body * 1.4
    for ln in fine:
        text(m, fy, z_fine, tk["colour.fine"], 400, ln, "fine")
        fy += z_fine * 1.4
    return {"fmt": fmt, "lang": lang, "w": W, "h": H, "els": els,
            "title": s_tab["title"] + " - " + name}


def model_texts(model):
    return [e["text"] for e in model["els"] if e["kind"] == "text"]


def model_facts(model):
    """Same facts as the SVG, grouped by role, for the HTML text list."""
    facts, last = [], None
    for e in model["els"]:
        if e["kind"] != "text":
            continue
        joiner = "" if model["lang"] == "zh" else " "
        if e["role"] == last:
            facts[-1] = facts[-1] + joiner + e["text"]
        else:
            facts.append(e["text"])
        last = e["role"]
    return facts


def render_svg(model):
    W, H = model["w"], model["h"]
    out = ['<svg xmlns="%s" width="%d" height="%d"' % (SVG_NS, W, H),
           ' viewBox="0 0 %d %d" role="img" aria-labelledby="pt" lang="%s">' % (W, H, HTML_LANG[model["lang"]]),
           "<title id=\"pt\">" + wrap_markup(esc(model["title"]), 100, 16) + "</title>"]
    for e in model["els"]:
        if e["kind"] == "rect":
            a = '<rect x="%d" y="%d" width="%d" height="%d" fill="%s"' % (e["x"], e["y"], e["w"], e["h"], e["fill"])
            if e.get("stroke"):
                a += '\n stroke="%s" stroke-width="%d"' % (e["stroke"], e["sw"])
            if e.get("dash"):
                a += ' stroke-dasharray="%s"' % e["dash"]
            out.append(a + "/>")
        else:
            out.append('<text x="%d" y="%d" font-family="sans-serif" font-size="%d" font-weight="%d" fill="%s"'
                       % (e["x"], e["y"], e["size"], e["weight"], e["fill"]))
            out.append(">" + wrap_markup(esc(e["text"]), 110, 1) + "</text>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def public_output_errors(model, svg):
    """R1 + R2 + R3 over every text run of a rendered poster, plus tier colours in the SVG bytes."""
    errs = []
    for t in model_texts(model):
        errs.extend(r1_errors(t) + r2_errors(t) + r3_text_errors(t))
    low = svg.lower()
    errs.extend("R1 tier colour " + c for c in TIER_COLOURS if c in low)
    if SAFETY[model["lang"]] not in model_facts(model):
        errs.append("R4 safety line missing")
    return errs


def sample_name(fmt, lang):
    return "v60-poster-%s-%s.svg" % (fmt, lang)


# ------------------------------------------------------------------ route files
CSS = """body { margin: 0; font-family: sans-serif; background: #fffaf2; color: #222222; line-height: 1.45; }
.top { background: #2e6b3f; color: #ffffff; padding: 16px 24px; }
.top h1 { margin: 0 0 8px; font-size: 26px; }
.banner, .status { margin: 4px 0; font-size: 16px; }
.layout { display: flex; flex-wrap: wrap; gap: 24px; padding: 24px; }
.panel { flex: 1 1 420px; background: #ffffff; border: 1px solid #d8cfc0; border-radius: 8px; padding: 16px; }
label { display: block; margin-top: 12px; font-weight: 700; }
input, select, button { font: inherit; margin-top: 4px; }
button { margin: 12px 8px 0 0; padding: 8px 14px; }
.note { color: #555555; font-size: 16px; }
.err { color: #8a1c14; font-weight: 700; min-height: 1.4em; }
.badge { background: #fff3cd; color: #222222; border: 1px solid #8a6d00; padding: 6px 10px; }
.preview svg { width: 100%; height: auto; border: 1px solid #d8cfc0; }
footer { padding: 16px 24px; color: #555555; }
"""

PRINT_CSS = """header, footer, .editor, .no-print, h2, h3, #facts { display: none; }
.layout, .panel { display: block; padding: 0; margin: 0; border: 0; }
.preview svg { width: 100%; height: auto; border: 0; }
""" + AT + """page { size: A4; margin: 0; }
"""

INDEX_HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy"
content="__CSP__">
<meta name="referrer" content="no-referrer">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Fur Good v6.0 fundraising poster [simulated]</title>
<link rel="stylesheet" href="poster.css">
<link rel="stylesheet" href="print.css" media="print">
<script src="poster.js" defer></script>
</head>
<body>
<header class="top">
<h1>AI Fur Good v6.0 trilingual fundraising poster</h1>
<p class="banner">Offline and zero upload: the poster is drawn inside this browser tab. Nothing is sent, posted
or stored. Every example is [simulated]. Posters never show internal queue labels, waiting-time estimates or
adoption predictions.</p>
<p class="status">BM and ZH copy: NEEDS_NATIVE_REVIEW. Shelter outcomes: UNMEASURED_PENDING_PILOT. The QR box is
a placeholder and encodes nothing. Bank, payment and account details, phone numbers and web addresses are
refused.</p>
<noscript><p class="banner">The editor needs scripts turned on. The pre-rendered samples below work without
scripts.</p></noscript>
</header>
<main class="layout">
<section class="panel editor" aria-labelledby="ed-h">
<h2 id="ed-h">1. Poster details</h2>
<label for="f-fmt">Format</label>
<select id="f-fmt">
"""

INDEX_TAIL = """</select>
<label for="f-name">Shelter name (at most 40 characters, no contact or payment details)</label>
<input id="f-name" type="text" maxlength="40" value="[simulated] Example Shelter">
<label for="f-goal">Goal in MYR (optional, whole number 1 to 100,000)</label>
<input id="f-goal" type="text" inputmode="numeric" maxlength="6" value="5000">
<p class="err" id="err" role="alert"></p>
<p class="badge" id="badge" hidden>NEEDS_NATIVE_REVIEW: this language has not been checked by a native speaker
yet.</p>
<button id="b-svg" type="button">Download SVG</button>
<button id="b-png" type="button">Download PNG</button>
<button id="b-print" type="button">Print</button>
<p class="note">Files are saved as v60-poster-FORMAT-LANGUAGE.svg or .png. Donate only through the shelter's
official channel and verify in person.</p>
</section>
<section class="panel" aria-labelledby="pv-h">
<h2 id="pv-h">2. Preview</h2>
<div id="preview" class="preview"></div>
<h3>Text on this poster</h3>
<ul id="facts"></ul>
</section>
<section class="panel no-print" aria-labelledby="sm-h">
<h2 id="sm-h">3. Static samples</h2>
<p>Twelve pre-rendered [simulated] samples (4 formats x 3 languages) with the same text as a list:
<a href="samples/index.html">open the sample list</a>.</p>
</section>
</main>
<footer>See also <a href="../v60_action_bridge/">the v6.0 action bridge</a> and
<a href="../v60_photo_coach/">the v6.0 photo coach</a>.</footer>
</body>
</html>
"""

JS = r"""// AI Fur Good v6.0 fundraising poster editor (generated by v60_fundraising_poster_gen.py).
// Vanilla ES2020, offline: no network APIs and no browser storage. Rules R1..R5 mirror the generator.
"use strict";
const SVG_NS = "http://www.w3.org/2000/svg";
const TOKENS = __TOKENS__;
const FORMATS = __FORMATS__;
const HTML_LANG = __HTML_LANG__;
const STRINGS = __STRINGS__;
const TIER_WORDS = __TIER_WORDS__;
const TIER_COLOURS = __TIER_COLOURS__;
const WAIT_WORDS = __WAIT_WORDS__;
const WAIT_PATTERNS = __WAIT_PATTERNS__;
const PAY_WORDS = __PAY_WORDS__;
const URL_PATTERNS = __URL_PATTERNS__;
const PHONE_PATTERN = __PHONE_PATTERN__;
const MAX_NAME = __MAX_NAME__;
const GOAL_MAX = __GOAL_MAX__;
const BASE_W = __BASE_W__;

function rnd(x) { return Math.floor(x + 0.5); }
function isWide(ch) { return ch.codePointAt(0) >= 0x2E80; }
function textWidth(s, size) {
  let w = 0.0;
  for (const ch of s) { w += size * (isWide(ch) ? 1.0 : 0.55); }
  return w;
}
function atomsOf(text) {
  const out = [];
  let cur = "";
  let sp = false;
  for (const ch of text) {
    if (ch === " ") {
      if (cur) { out.push([cur, sp]); cur = ""; sp = false; }
      sp = out.length > 0;
    } else if (isWide(ch)) {
      if (cur) { out.push([cur, sp]); cur = ""; sp = false; }
      out.push([ch, sp]);
      sp = false;
    } else {
      cur += ch;
    }
  }
  if (cur) { out.push([cur, sp]); }
  return out;
}
function wrapText(text, size, maxW) {
  const lines = [];
  let line = "";
  let w = 0.0;
  for (const [tok, sp] of atomsOf(text)) {
    const tw = textWidth(tok, size);
    const add = tw + ((sp && line) ? textWidth(" ", size) : 0.0);
    if (line && w + add > maxW) { lines.push(line); line = tok; w = tw; }
    else { line += ((sp && line) ? " " : "") + tok; w += add; }
  }
  if (line) { lines.push(line); }
  for (const ln of lines) { if (textWidth(ln, size) > maxW) { throw new Error("Text is too wide."); } }
  return lines;
}
function hasWord(text, word) {
  const t = text.toLowerCase();
  if (/^[a-z][a-z .']*$/.test(word)) {
    const safe = word.replace(/[.]/g, "\\.");
    return new RegExp("(?:^|[^a-z0-9])" + safe + "(?:$|[^a-z0-9])").test(t);
  }
  return t.includes(word);
}
function ruleErrors(text) {
  const t = text.toLowerCase();
  const errs = [];
  for (const w of TIER_WORDS) { if (hasWord(text, w)) { errs.push("R1: queue or urgency words are not allowed."); } }
  for (const w of WAIT_WORDS) { if (hasWord(text, w)) { errs.push("R2: waiting-time or prediction words."); } }
  for (const p of WAIT_PATTERNS) { if (new RegExp(p).test(t)) { errs.push("R2: day ranges are not allowed."); } }
  for (const w of PAY_WORDS) { if (hasWord(text, w)) { errs.push("R3: payment or contact details."); } }
  for (const p of URL_PATTERNS) { if (new RegExp(p).test(t)) { errs.push("R3: web addresses are refused."); } }
  if (t.includes(String.fromCharCode(64))) { errs.push("R3: email addresses are refused."); }
  if (new RegExp(PHONE_PATTERN).test(t)) { errs.push("R3: phone or account numbers are refused."); }
  return errs;
}
function validateGoal(raw) {
  if (raw === "") { return null; }
  if (!/^[1-9][0-9]{0,5}$/.test(raw) || Number(raw) > GOAL_MAX) {
    throw new Error("R3: goal must be a whole number 1 to 100,000.");
  }
  return Number(raw);
}
function validateName(name) {
  if (!name.trim()) { throw new Error("Enter a shelter name."); }
  if ([...name].length > MAX_NAME) { throw new Error("Name is longer than 40 characters."); }
  const errs = ruleErrors(name);
  if (errs.length) { throw new Error(errs[0]); }
  return name;
}
function fmtMyr(goal) {
  const s = String(goal);
  let out = "";
  for (let i = 0; i < s.length; i += 1) {
    if (i > 0 && (s.length - i) % 3 === 0) { out += ","; }
    out += s[i];
  }
  return "MYR " + out;
}
function posterModel(fmt, lang, name, goalRaw) {
  const tk = TOKENS;
  const dims = FORMATS[fmt];
  validateName(name);
  const goal = validateGoal(goalRaw);
  const st = STRINGS[lang];
  const W = dims[0];
  const H = dims[1];
  const s = W / BASE_W;
  const m = tk["space.margin"] * s;
  const maxw = W - 2 * m;
  const zTitle = rnd(tk["type.title"] * s);
  const zName = rnd(tk["type.name"] * s);
  const zBody = rnd(tk["type.body"] * s);
  const zFine = rnd(tk["type.fine"] * s);
  const els = [
    { kind: "rect", x: 0, y: 0, w: W, h: H, fill: tk["colour.bg"] },
    { kind: "rect", x: 0, y: 0, w: W, h: rnd(tk["band.height"] * s), fill: tk["colour.band"] },
  ];
  const text = (x, y, size, fill, weight, t, role) => {
    els.push({ kind: "text", x: rnd(x), y: rnd(y), size, fill, weight, text: t, role });
  };
  if (textWidth(name, zName) > maxw) { throw new Error("Name is too wide for the band."); }
  text(m, 95 * s, zName, tk["colour.band_text"], 700, name, "name");
  let y = (tk["band.height"] + 90) * s;
  for (const ln of wrapText(st.title, zTitle, maxw)) {
    text(m, y, zTitle, tk["colour.ink"], 700, ln, "title");
    y += zTitle * 1.25;
  }
  y += 10 * s;
  for (const ln of wrapText(st.body, zBody, maxw)) {
    text(m, y, zBody, tk["colour.ink"], 400, ln, "body");
    y += zBody * 1.4;
  }
  y += 20 * s;
  const goalLine = goal !== null ? st.goal_label + ": " + fmtMyr(goal) : st.goal_none;
  for (const ln of wrapText(goalLine, zName, maxw)) {
    text(m, y, zName, tk["colour.ink"], 700, ln, "goal");
    y += zName * 1.25;
  }
  if (goal !== null) {
    els.push({ kind: "rect", x: rnd(m), y: rnd(y - 10 * s), w: rnd(tk["goal.bar_w"] * s), h: rnd(tk["goal.bar_h"] * s),
      fill: "none", stroke: tk["colour.ink"], sw: rnd(3 * s) });
    y += (tk["goal.bar_h"] + 10) * s;
  }
  const qy = y + 20 * s;
  const q = tk["qr.size"] * s;
  els.push({ kind: "rect", x: rnd(m), y: rnd(qy), w: rnd(q), h: rnd(q), fill: "#ffffff", stroke: tk["colour.ink"],
    sw: rnd(3 * s), dash: rnd(12 * s) + " " + rnd(8 * s) });
  const lx = m + q + 30 * s;
  let ly = qy + q / 2.0;
  for (const ln of wrapText(st.qr_label, zFine, W - m - lx)) {
    text(lx, ly, zFine, tk["colour.fine"], 400, ln, "qr");
    ly += zFine * 1.4;
  }
  const fine = wrapText(st.fine, zFine, maxw);
  const safety = wrapText(st.safety, zBody, maxw);
  let fy = H - m - (fine.length - 1) * zFine * 1.4;
  let sy = fy - zFine * 1.4 - 20 * s - (safety.length - 1) * zBody * 1.4;
  if (qy + q + 20 * s > sy - zBody || ly > sy - zBody) { throw new Error("Layout overflow."); }
  for (const ln of safety) { text(m, sy, zBody, tk["colour.ink"], 700, ln, "safety"); sy += zBody * 1.4; }
  for (const ln of fine) { text(m, fy, zFine, tk["colour.fine"], 400, ln, "fine"); fy += zFine * 1.4; }
  return { fmt, lang, w: W, h: H, els, title: st.title + " - " + name };
}
function escXml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
}
function renderSvg(model) {
  const out = ['<svg xmlns="' + SVG_NS + '" width="' + model.w + '" height="' + model.h + '" viewBox="0 0 ' +
    model.w + " " + model.h + '" role="img" aria-labelledby="pt" lang="' + HTML_LANG[model.lang] + '">',
    '<title id="pt">' + escXml(model.title) + "</title>"];
  for (const e of model.els) {
    if (e.kind === "rect") {
      let a = '<rect x="' + e.x + '" y="' + e.y + '" width="' + e.w + '" height="' + e.h + '" fill="' + e.fill + '"';
      if (e.stroke) { a += ' stroke="' + e.stroke + '" stroke-width="' + e.sw + '"'; }
      if (e.dash) { a += ' stroke-dasharray="' + e.dash + '"'; }
      out.push(a + "/>");
    } else {
      out.push('<text x="' + e.x + '" y="' + e.y + '" font-family="sans-serif" font-size="' + e.size +
        '" font-weight="' + e.weight + '" fill="' + e.fill + '">' + escXml(e.text) + "</text>");
    }
  }
  out.push("</svg>");
  return out.join("\n") + "\n";
}
function publicErrors(model, svg) {
  const errs = [];
  for (const e of model.els) { if (e.kind === "text" && e.role !== "name") { errs.push(...ruleErrors(e.text)); } }
  for (const c of TIER_COLOURS) { if (svg.toLowerCase().includes(c)) { errs.push("R1: tier colour."); } }
  return errs;
}
function factsOf(model) {
  const facts = [];
  let last = null;
  const joiner = model.lang === "zh" ? "" : " ";
  for (const e of model.els) {
    if (e.kind !== "text") { continue; }
    if (e.role === last) { facts[facts.length - 1] += joiner + e.text; } else { facts.push(e.text); }
    last = e.role;
  }
  return facts;
}
function drawCanvas(model) {
  const c = document.createElement("canvas");
  c.width = model.w;
  c.height = model.h;
  const ctx = c.getContext("2d");
  for (const e of model.els) {
    if (e.kind === "rect") {
      if (e.fill !== "none") { ctx.fillStyle = e.fill; ctx.fillRect(e.x, e.y, e.w, e.h); }
      if (e.stroke) {
        ctx.setLineDash(e.dash ? e.dash.split(" ").map(Number) : []);
        ctx.lineWidth = e.sw;
        ctx.strokeStyle = e.stroke;
        ctx.strokeRect(e.x, e.y, e.w, e.h);
        ctx.setLineDash([]);
      }
    } else {
      ctx.font = (e.weight === 700 ? "700 " : "400 ") + e.size + "px sans-serif";
      ctx.fillStyle = e.fill;
      ctx.textBaseline = "alphabetic";
      ctx.fillText(e.text, e.x, e.y);
    }
  }
  return c;
}
function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
const state = { model: null, svg: "" };
function el(id) { return document.getElementById(id); }
function refresh() {
  const fmt = el("f-fmt").value;
  const lang = el("f-lang").value;
  el("badge").hidden = lang === "en";
  try {
    const model = posterModel(fmt, lang, el("f-name").value, el("f-goal").value.trim());
    const svg = renderSvg(model);
    const errs = publicErrors(model, svg);
    if (errs.length) { throw new Error(errs[0]); }
    state.model = model;
    state.svg = svg;
    const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
    el("preview").replaceChildren(document.importNode(doc.documentElement, true));
    el("facts").replaceChildren(...factsOf(model).map((t) => {
      const li = document.createElement("li");
      li.textContent = t;
      return li;
    }));
    el("err").textContent = "";
  } catch (err) {
    state.model = null;
    el("err").textContent = err.message;
  }
}
function fileName(ext) { return "v60-poster-" + state.model.fmt + "-" + state.model.lang + "." + ext; }
function downloadSvg() {
  if (!state.model) { return; }
  const node = el("preview").firstElementChild;
  const text = new XMLSerializer().serializeToString(node);
  saveBlob(new Blob([text], { type: "image/svg+xml" }), fileName("svg"));
}
function downloadPng() {
  if (!state.model) { return; }
  const name = fileName("png");
  drawCanvas(state.model).toBlob((blob) => { if (blob) { saveBlob(blob, name); } }, "image/png");
}
document.addEventListener("DOMContentLoaded", () => {
  for (const id of ["f-fmt", "f-lang", "f-name", "f-goal"]) { el(id).addEventListener("input", refresh); }
  el("b-svg").addEventListener("click", downloadSvg);
  el("b-png").addEventListener("click", downloadPng);
  el("b-print").addEventListener("click", () => window.print());
  refresh();
});
"""


def _js_table():
    lines = ["{"]
    for lang in LANGS:
        lines.append("  %s: {" % lang)
        for k in REQUIRED_KEYS:
            lines.append("    %s: %s," % (k, js_string(STRINGS[lang][k], "      ", 90)))
        lines.append("  },")
    lines.append("}")
    return "\n".join(lines)


def _js_list(items):
    lines = ["["]
    for it in items:
        lines.append("  %s," % js_string(it, "    ", 90))
    lines.append("]")
    return "\n".join(lines)


def build_js():
    tok = "{\n" + "".join('  "%s": %s,\n' % (k, json.dumps(TOKENS[k])) for k in sorted(TOKENS)) + "}"
    fmts = "{\n" + "".join('  %s: [%d, %d],\n' % (f, w, h) for f, w, h in FORMATS) + "}"
    rep = {
        "__TOKENS__": tok,
        "__FORMATS__": fmts,
        "__HTML_LANG__": json.dumps(HTML_LANG, sort_keys=True),
        "__STRINGS__": _js_table(),
        "__TIER_WORDS__": _js_list(TIER_WORDS),
        "__TIER_COLOURS__": json.dumps(list(TIER_COLOURS)),
        "__WAIT_WORDS__": _js_list(WAIT_WORDS),
        "__WAIT_PATTERNS__": _js_list(WAIT_PATTERNS),
        "__PAY_WORDS__": _js_list(PAY_WORDS),
        "__URL_PATTERNS__": _js_list(URL_PATTERNS),
        "__PHONE_PATTERN__": js_string(PHONE_PATTERN),
        "__MAX_NAME__": str(MAX_NAME),
        "__GOAL_MAX__": str(GOAL_MAX),
        "__BASE_W__": str(BASE_W),
    }
    out = JS
    for k in sorted(rep):
        out = out.replace(k, rep[k])
    return out


def build_index():
    opts = []
    for f, w, h in FORMATS:
        opts.append('<option value="%s">%s (%d x %d)</option>' % (f, f, w, h))
    lang_opts = ['</select>', '<label for="f-lang">Language</label>', '<select id="f-lang">',
                 '<option value="en">English</option>', '<option value="bm">Bahasa Melayu</option>',
                 '<option value="zh">' + esc("\u4e2d\u6587") + ' (Chinese)</option>']
    return INDEX_HEAD.replace("__CSP__", CSP) + "\n".join(opts + lang_opts) + "\n" + INDEX_TAIL


def build_samples():
    files, items = {}, []
    for f, _, _ in FORMATS:
        for lang in LANGS:
            model = poster_model(f, lang, SAMPLE_NAME, str(SAMPLE_GOAL))
            svg = render_svg(model)
            errs = public_output_errors(model, svg)
            if errs:
                raise RuleError(errs[0])
            name = sample_name(f, lang)
            files["samples/" + name] = svg.encode("ascii")
            items.append((name, lang, model_facts(model)))
    html = ["<!DOCTYPE html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
            '<meta http-equiv="Content-Security-Policy"', 'content="%s">' % CSP,
            '<meta name="referrer" content="no-referrer">',
            "<title>AI Fur Good v6.0 poster samples [simulated]</title>",
            '<link rel="stylesheet" href="../poster.css">', "</head>", "<body>", '<main class="panel">',
            "<h1>v6.0 fundraising poster samples [simulated]</h1>",
            "<p>Each SVG has role=img and a title; the list repeats the same text. BM and ZH: NEEDS_NATIVE_REVIEW."
            "</p>"]
    for name, lang, facts in items:
        html.append('<h2><a href="%s">%s</a></h2>' % (name, name))
        html.append('<ul lang="%s">' % HTML_LANG[lang])
        for t in facts:
            html.append("<li>" + wrap_markup(esc(t), 110, 4) + "</li>")
        html.append("</ul>")
    html.extend(['<p><a href="../index.html">Back to the poster editor</a></p>', "</main>", "</body>",
                 "</html>"])
    files["samples/index.html"] = ("\n".join(html) + "\n").encode("ascii")
    return files


def route_metadata():
    return {
        "generator": GEN_NAME,
        "version": GEN_VERSION,
        "route": "/" + ROUTE + "/",
        "c_dem_1": C_DEM_1,
        "review": {"en": EN_STATUS, "bm": NNR, "zh": NNR},
        "rules": ["R1 no tier text, tier colour or urgency word", "R2 no wait-time interval or prediction",
                  "R3 goal MYR 1..100000, no payment/contact/URL, QR placeholder only",
                  "R4 fixed official-channel safety line EN/BM/ZH", "R5 per-language ASCII JSON tables"],
        "csp": CSP,
        "status": "UNMEASURED_PENDING_PILOT",
    }


def build_files():
    """Every file of the route, keyed by path relative to the out-dir. Deterministic bytes."""
    errs = contrast_errors(TOKENS)
    blobs = dict((lang, table_bytes(table_entries(lang))) for lang in LANGS)
    errs += table_file_errors(blobs)
    if errs:
        raise RuleError(errs[0])
    r = ROUTE + "/"
    files = {
        r + "index.html": build_index().encode("ascii"),
        r + "poster.js": build_js().encode("ascii"),
        r + "poster.css": CSS.encode("ascii"),
        r + "print.css": PRINT_CSS.encode("ascii"),
        r + "tokens.json": (json.dumps(TOKENS, indent=1, sort_keys=True) + "\n").encode("ascii"),
    }
    for lang in LANGS:
        files[r + "strings/%s.json" % lang] = blobs[lang]
    for rel, data in build_samples().items():
        files[r + rel] = data
    meta = route_metadata()
    meta["files"] = [{"path": rel[len(r):], "sha256": sha256_bytes(files[rel])} for rel in sorted(files)]
    files[r + "MANIFEST.json"] = (json.dumps(meta, indent=1, sort_keys=True) + "\n").encode("ascii")
    herrs = []
    for rel in sorted(files):
        herrs.extend(hygiene_errors(rel, files[rel], generated=True))
    if herrs:
        raise RuleError(herrs[0])
    return files


# ------------------------------------------------------------------ selftest
def _expect_rule_error(fn):
    try:
        fn()
    except RuleError:
        return True
    return False


def selftest_cases():
    c = []
    base = dict((lang, table_entries(lang)) for lang in LANGS)
    c.append(("r5_tables_clean", not table_errors(base)))

    def tamper(lang, key, field, value):
        t = json.loads(json.dumps(base))
        for e in t[lang]:
            if e["key"] == key:
                e[field] = value
        return t
    miss = json.loads(json.dumps(base))
    miss["bm"] = [e for e in miss["bm"] if e["key"] != "qr_label"]
    c.append(("r5_missing_bm_key", bool(table_errors(miss))))
    miss = json.loads(json.dumps(base))
    miss["zh"] = [e for e in miss["zh"] if e["key"] != "title"]
    c.append(("r5_missing_zh_key", bool(table_errors(miss))))
    c.append(("r5_en_fallback_bm", bool(table_errors(tamper("bm", "title", "text", STRINGS["en"]["title"])))))
    c.append(("r5_en_fallback_zh", bool(table_errors(tamper("zh", "fine", "text", STRINGS["en"]["fine"])))))
    c.append(("r5_synthetic_leak_bm", bool(table_errors(tamper("bm", "body", "text",
                                                                "Zon pusat Klang (synthetic)")))))
    c.append(("r5_latin_in_zh", bool(table_errors(tamper("zh", "body", "text", "\u5e2e\u52a9 help")))))
    c.append(("r5_status_tamper", bool(table_errors(tamper("zh", "title", "review_status", EN_STATUS)))))
    c.append(("r5_non_ascii_file", bool(table_file_errors({"en": table_bytes(base["en"]),
                                                            "bm": table_bytes(base["bm"]),
                                                            "zh": json.dumps(base["zh"], ensure_ascii=False)
                                                            .encode("utf-8")}))))
    c.append(("r4_safety_tamper", bool(table_errors(tamper("en", "safety", "text", "Send money now.")))))
    c.append(("r1_tier_word_table", bool(table_errors(tamper("en", "title", "text", "Urgency: CRITICAL")))))
    c.append(("r1_bm_tier_word", bool(r1_errors("Keutamaan: TINGGI"))))
    c.append(("r1_zh_tier_word", bool(r1_errors("\u7d27\u6025\u9886\u517b"))))
    c.append(("r2_days_en", bool(r2_errors("Expected 21-64 days"))))
    c.append(("r2_days_bm", bool(r2_errors("Anggaran menunggu 21-64 hari (selang 90%)"))))
    c.append(("r2_days_zh", bool(r2_errors("21\u5929"))))
    c.append(("r2_clean", not r2_errors(STRINGS["en"]["body"])))
    c.append(("r3_goal_ok", validate_goal("100000") == 100000 and validate_goal("") is None))
    for bad in ("0", "100001", "-5", "5,000", "05", "1e3", " 7"):
        c.append(("r3_goal_reject_" + bad.strip().replace(",", "c") or "sp",
                  _expect_rule_error(lambda b=bad: validate_goal(b))))
    for label, bad in (("bank", "Maybank 5123 4567 8901"), ("phone", "Call 012-345 6789"),
                       ("url", "give at example.my"), ("www", "www.shelter"), ("scheme", "x://y"),
                       ("email", "pay" + AT + "x"), ("zh_bank", "\u94f6\u884c"), ("account", "akaun 99")):
        c.append(("r3_name_reject_" + label, _expect_rule_error(lambda b=bad: validate_name(b))))
    c.append(("r3_name_ok", validate_name(SAMPLE_NAME) == SAMPLE_NAME))
    c.append(("contrast_ok", not contrast_errors(TOKENS)))
    low = dict(TOKENS)
    low["colour.fine"] = "#8a8a8a"
    c.append(("contrast_small_text_reject", bool(contrast_errors(low))))
    tier = dict(TOKENS)
    tier["colour.band"] = "#b3261e"
    c.append(("band_tier_colour_reject", bool(contrast_errors(tier))))
    tiny = dict(TOKENS)
    tiny["type.fine"] = 20
    c.append(("fine_below_22_reject", bool(contrast_errors(tiny))))
    ok_all = True
    for f, _, _ in FORMATS:
        for lang in LANGS:
            for goal in ("", "100000"):
                mdl = poster_model(f, lang, "W" * MAX_NAME if lang == "en" else SAMPLE_NAME, goal)
                ok_all = ok_all and not public_output_errors(mdl, render_svg(mdl))
    c.append(("layout_all_12_formats_langs", ok_all))
    mdl = poster_model("whatsapp", "en", SAMPLE_NAME, "5000")
    c.append(("public_tier_colour_detect", bool(public_output_errors(mdl, render_svg(mdl) + "#B3261E"))))
    c.append(("wrap_zh_comment", "<!--\n-->" in wrap_markup(esc("\u5e2e" * 30), 60)))
    c.append(("wrap_space", wrap_markup("aaaa bbbb cccc", 12) == "aaaa\nbbbb\ncccc"))
    c.append(("hyg_clean", not hygiene_errors("t", b"ok\n")))
    c.append(("hyg_at", bool(hygiene_errors("t", (AT + "x\n").encode("ascii")))))
    c.append(("hyg_dlt", bool(hygiene_errors("t", (DLT + "\n").encode("ascii")))))
    c.append(("hyg_width", bool(hygiene_errors("t", b"x" * 120 + b"\n"))))
    c.append(("hyg_crlf", bool(hygiene_errors("t", b"x\r\n"))))
    c.append(("hyg_print_page_only", not hygiene_errors("print.css", (AT + "page { size: A4; }\n").encode(),
                                                        generated=True)))
    c.append(("hyg_print_media_reject", bool(hygiene_errors("print.css", (AT + "media x {}\n").encode(),
                                                            generated=True))))
    return c


def run_selftest():
    cases = selftest_cases()
    lines = ["%s selftest.%s" % ("PASS" if ok else "FAIL", n) for n, ok in cases]
    fails = sum(1 for _, ok in cases if not ok)
    digest = sha256_bytes("\n".join("%s=%s" % (n, ok) for n, ok in cases).encode("ascii"))[:12]
    lines.append("SELFTEST %s %d/%d digest=%s" % ("GO" if not fails else "NO_GO", len(cases) - fails,
                                                   len(cases), digest))
    return lines, fails


# ------------------------------------------------------------------ CLI
def default_paths(args):
    pack_dir = os.path.dirname(os.path.abspath(__file__))
    scratch = os.path.abspath(args.scratch) if args.scratch else os.path.dirname(pack_dir)
    repo = os.path.abspath(args.repo) if args.repo else DEFAULT_REPO
    return pack_dir, scratch, repo


def emit_manifest(files):
    meta = route_metadata()
    lines, tree = manifest_lines(files)
    meta["files"] = [{"path": ln.split("  ", 1)[1], "sha256": ln.split("  ", 1)[0],
                      "size": len(files[ln.split("  ", 1)[1]])} for ln in lines]
    meta["tree_sha256"] = tree
    meta["pins"] = dict((label, digest[:12]) for label, _, digest in FROZEN_PACKS)
    meta["head"] = HEAD_SHA[:12]
    return json.dumps(meta, indent=1, sort_keys=True) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Item 949 v6.0 fundraising poster route generator (offline)")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--emit-manifest", action="store_true")
    mode.add_argument("--verify-pins", action="store_true")
    mode.add_argument("--selftest", action="store_true")
    mode.add_argument("--build", action="store_true")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--repo", default=None)
    ap.add_argument("--scratch", default=None)
    args = ap.parse_args(argv)
    pack_dir, scratch, repo = default_paths(args)
    try:
        if args.selftest:
            lines, fails = run_selftest()
            sys.stdout.write("MODE selftest\n" + "\n".join(lines) + "\n")
            return 0 if not fails else 1
        if args.emit_manifest:
            out = emit_manifest(build_files())
        elif args.verify_pins:
            lines = [verify_head(repo)] + verify_frozen_packs(scratch)
            out = "MODE verify-pins\n" + "\n".join(lines) + "\nVERDICT V60_POSTER_PINS_GO checks=%d\n" % len(lines)
        else:
            if args.out_dir is None:
                raise Refusal("--build needs --out-dir")
            verify_head(repo)
            verify_frozen_packs(scratch)
            real = check_out_dir(args.out_dir, protected_roots(repo, scratch, pack_dir))
            files = build_files()
            write_tree(real, files)
            lines, tree = manifest_lines(files)
            out = ("MODE build\n" + "\n".join(lines) + "\nBUILD V60_POSTER_GO files=%d tree=%s\n"
                   % (len(files), tree))
    except (PinError, Refusal, RuleError) as exc:
        sys.stderr.write("REFUSED %s: %s\n" % (type(exc).__name__, exc))
        return 2
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
