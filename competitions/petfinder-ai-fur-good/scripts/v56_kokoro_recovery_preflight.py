"""v5.6 Kokoro-82M offline recovery diagnosis and cue-33 re-render preflight (Item 751; Python 3.9+, stdlib only).

Offline and text-only: no network, no subprocess, no ffmpeg, no TTS inference, no downloads, no regular expressions,
no dynamic code. The tool only looks at a candidate local Kokoro weight directory, the frozen Item 744 cue-33 patch
plan and the patched SRT, and says whether a Kokoro re-render of the v5.6 demo video could start. It never renders,
so the video stays MP4_HOLD_PENDING_KOKORO until the owner renders, listens and gets a blind review. The online
v5.2.2 weights are not read and not touched.

Commands (exit 0 GO, 1 HOLD with a JSON report on stdout, 2 refused: stdout empty, one ASCII error line on stderr):
  diagnose-kokoro-dir        --model-dir <abs dir> [--expected-sums <json file>]
  verify-rerender-readiness  --model-dir <abs dir> --plan <cue33_patch_plan.json> --srt <patched srt>
  simulate-recovery-matrix   [--fs-dir <empty abs dir>]
  redos-bench
There is no --help.
"""

import gc
import hashlib
import json
import os
import stat
import sys
import time

SCHEMA = "petfinder-v56-kokoro-recovery-preflight/1"
ITEM = 751

# ---------------------------------------------------------------------------------------------------- frozen pins
# Kokoro-82M v1.0 int8 (Apache-2.0) as pinned by the frozen v5.2.1 renderer (scripts/v521_render_demo_video.py,
# KOKORO_FILES) and named in docs/v56_demo_video_runbook.md. Sizes are not pinned (only capped); SHA-256 decides.
KOKORO_ONNX = "kokoro-v1.0.int8.onnx"
KOKORO_VOICES = "voices-v1.0.bin"
KOKORO_CONFIG = "config.json"
FROZEN_PINS = (
    (KOKORO_ONNX, "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb", 100000000),
    (KOKORO_VOICES, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d", 45000000),
    (KOKORO_CONFIG, "5abb01e2403b072bf03d04fde160443e209d7a0dad49a423be15196b9b43c17f", 65536),
)
KOKORO_VOICE = "am_michael"
WEIGHTS_BUDGET_BYTES = 150000000          # < 150 MB on disk and in the streaming hasher's reach
READ_CHUNK = 4194304                      # 4 MiB streaming buffer (low RAM)
MAX_DIR_ENTRIES = 4096

# Frozen Item 744 cue-33 contract (docs/v56_cue33_trilingual_coherence.md).
CUE33_BEFORE_MS = 313
CUE33_AFTER_MS = 1000
CUE_COUNT = 35
TOTAL_MS = 174500
FROZEN_CAP_MS = 175000
SPEC_CAP_MS = 180000
MIN_MARGIN_MS = 500
CUE32_AFTER = (163500, 168000)
CUE33_AFTER = (168000, 169000)
PLAN_SHA256 = "37e43b9523a4efb93be7287f91905130e9d3f58a56af14addfbd7f024525726e"
PATCHED_SRT_SHA256 = "a01fc49880357baf8630ad345b42908884854598a7c8b3737caba37683e40c70"
PACK_SUMS_SHA12 = "aa2e6424b81c"

MP4_HOLD = "MP4_HOLD_PENDING_KOKORO"
V_MISSING = "HOLD_KOKORO_WEIGHTS_MISSING"
V_UNREADABLE = "HOLD_KOKORO_UNREADABLE"
V_MISMATCH = "HOLD_KOKORO_HASH_MISMATCH"
V_VERIFIED = "KOKORO_WEIGHTS_VERIFIED"
V_DOC_DRIFT = "HOLD_DOC_DRIFT"
R_READY = "RERENDER_INPUTS_READY"
R_HOLD_KOKORO = "RERENDER_HOLD_PENDING_KOKORO"
R_HOLD_CUE33 = "RERENDER_HOLD_CUE33_CONTRACT"
ONLINE_WEIGHTS = "ONLINE_V522_WEIGHTS_FROZEN_UNTOUCHED"

# Strings the frozen docs/scripts must still contain (DOC_DRIFT otherwise).
DOC_RUNBOOK = "docs/v56_demo_video_runbook.md"
DOC_CUE33 = "docs/v56_cue33_trilingual_coherence.md"
SCRIPT_V521 = "scripts/v521_render_demo_video.py"
DOC_NEEDLES = (
    (DOC_RUNBOOK, ("`kokoro-v1.0.int8.onnx` `6e742170d309...`", "`voices-v1.0.bin` `bca610b8308e...`",
                   "`config.json`", "voice `am_michael`", "KOKORO_MISSING_FAIL_CLOSED")),
    (DOC_CUE33, ("`313 ms`", "`1,000`", "`174,500 ms`", "`175,000 ms`", "35-cue", "MP4_HOLD_PENDING_KOKORO",
                 "`a01fc4988035`", "`37e43b9523a4`")),
    (SCRIPT_V521, tuple('"%s", "%s"' % (n, h) for n, h, _c in FROZEN_PINS) + ('KOKORO_VOICE = "am_michael"',)),
)
DOC_CAP = 1048576

# JSON hygiene limits.
MAX_DEPTH = 64
MAX_NODES = 16384
MAX_INT_DIGITS = 64
MAX_INT_ABS = 10 ** MAX_INT_DIGITS - 1
MAX_NUM_CHARS = 400
MAX_STR_CHARS = 65536
MAX_TOTAL_STR_CHARS = 262144              # cumulative expanded string characters (keys + values) per tree
PLAN_CAP = 65536
SUMS_CAP = 4096
SRT_CAP = 65536
MAX_PATH = 1024

_HEX = frozenset("0123456789abcdef")
_DIGITS = frozenset("0123456789")
_SRT_ALLOWED = bytes(range(32, 127)) + b"\n"
_O_RD = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
_O_DIR = _O_RD | getattr(os, "O_DIRECTORY", 0)


class Refusal(Exception):
    """Bad input: exit 2, stdout empty."""


class Malformed(Exception):
    """Content that fails strict JSON/SRT/type hygiene (becomes a HOLD finding)."""


# ------------------------------------------------------------------------------------------------ JSON hygiene

def _str_ok(x):
    """Exact str: length cap, then (non-ASCII only) a lone-surrogate check. Callers charge the string against the
    cumulative character budget before calling this, so the UTF-8 encode never runs past that budget."""
    if len(x) > MAX_STR_CHARS:
        raise Malformed("string too long")
    if not x.isascii():
        try:
            x.encode("utf-8")
        except UnicodeEncodeError:
            raise Malformed("lone surrogate") from None


def _leaf_ok(x):
    t = type(x)
    if t is str:
        _str_ok(x)
    elif t is int:
        bl = x.bit_length()
        if bl > 213 or (bl == 213 and abs(x) > MAX_INT_ABS):
            raise Malformed("integer too long")
    elif t is float:
        if x != x or x in (float("inf"), float("-inf")):
            raise Malformed("non-finite float")
    elif t is bool or x is None:
        pass
    else:
        raise Malformed("not a JSON type")


def check_tree(root):
    """Iterative post-order validator: exact JSON types, string keys, no lone surrogates, ints <= 64 digits, finite
    floats, depth <= 64, no cycles, < 16,384 distinct edges (width guard before any child is visited), < 16,384
    expanded nodes and at most 262,144 expanded string characters (dict keys and string values; both memoised per
    container, so shared DAGs are counted as their expansion). Returns the expanded node count."""
    if type(root) not in (dict, list):
        if type(root) is str and len(root) > MAX_TOTAL_STR_CHARS:
            raise Malformed("too many string characters")
        _leaf_ok(root)
        return 1
    memo = {}
    onpath = set()
    alive = []
    edges = 0
    chars = 0
    stack = []

    def charge(n):
        nonlocal chars
        chars += n
        if chars > MAX_TOTAL_STR_CHARS:
            raise Malformed("too many string characters")

    def enter(node):
        nonlocal edges
        n = len(node)
        if n >= MAX_NODES:
            raise Malformed("container too wide")
        edges += n
        if edges >= MAX_NODES:
            raise Malformed("too many nodes")
        if len(stack) >= MAX_DEPTH:
            raise Malformed("too deep")
        kc = 0
        if type(node) is dict:
            for k in node:
                if type(k) is not str:
                    raise Malformed("non-string key")
                charge(len(k))
                kc += len(k)
                _str_ok(k)
            kids = list(node.values())
        else:
            kids = node
        onpath.add(id(node))
        alive.append(node)
        stack.append([node, kids, 0, 1, kc])

    enter(root)
    while stack:
        fr = stack[-1]
        kids = fr[1]
        if fr[2] < len(kids):
            c = kids[fr[2]]
            fr[2] += 1
            tc = type(c)
            if tc is dict or tc is list:
                cid = id(c)
                if cid in onpath:
                    raise Malformed("cycle")
                if cid in memo:
                    mn, mc = memo[cid]
                    fr[3] += mn
                    fr[4] += mc
                    charge(mc)
                else:
                    enter(c)
            elif tc is str:
                charge(len(c))
                fr[4] += len(c)
                _str_ok(c)
                fr[3] += 1
            else:
                _leaf_ok(c)
                fr[3] += 1
            if fr[3] >= MAX_NODES:
                raise Malformed("too many nodes")
            continue
        stack.pop()
        node = fr[0]
        onpath.discard(id(node))
        memo[id(node)] = (fr[3], fr[4])
        if stack:
            stack[-1][3] += fr[3]
            stack[-1][4] += fr[4]
            if stack[-1][3] >= MAX_NODES:
                raise Malformed("too many nodes")
    return memo[id(root)][0]


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise Malformed("duplicate key")
        d[k] = v
    return d


def _pint(s):
    if len(s) > MAX_INT_DIGITS + 1:
        raise Malformed("integer too long")
    return int(s)


def _pfloat(s):
    if len(s) > MAX_NUM_CHARS:
        raise Malformed("number too long")
    v = float(s)
    if v != v or v in (float("inf"), float("-inf")):
        raise Malformed("non-finite float")
    return v


def _pconst(s):
    raise Malformed("non-finite constant")


def strict_json(data, cap):
    """bytes -> validated JSON value (Malformed on any hygiene failure)."""
    if type(data) is not bytes:
        raise Malformed("not bytes")
    if len(data) > cap:
        raise Malformed("over size cap")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Malformed("not UTF-8") from None
    try:
        v = json.loads(text, object_pairs_hook=_pairs, parse_int=_pint, parse_float=_pfloat,
                       parse_constant=_pconst)
    except Malformed:
        raise
    except RecursionError:
        raise Malformed("too deep") from None
    except (ValueError, TypeError, ArithmeticError):
        raise Malformed("not strict JSON") from None
    check_tree(v)
    return v


def dumps(obj):
    check_tree(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


# ---------------------------------------------------------------------------------------------------- paths/IO

def check_path(p, flag):
    """Lexical rules: exact str, absolute, ASCII printable, normalised (no '', '.', '..' components, no '//', no
    trailing '/'), at most 1,024 characters."""
    if type(p) is not str or not p:
        raise Refusal("%s must be a non-empty path" % flag)
    if len(p) > MAX_PATH:
        raise Refusal("%s is too long" % flag)
    if not p.isascii() or not p.isprintable():
        raise Refusal("%s must be printable ASCII" % flag)
    if p[0] != "/" or p == "/":
        raise Refusal("%s must be an absolute path below /" % flag)
    for part in p[1:].split("/"):
        if part in ("", ".", ".."):
            raise Refusal("%s must be normalised" % flag)
    return p


def _components(p):
    parts = p[1:].split("/")
    out = []
    cur = ""
    for part in parts:
        cur = cur + "/" + part
        out.append((cur, part))
    return out


def _parent(p):
    i = p.rfind("/")
    return p[:i] or "/"


def _listing_has(parent, name):
    """True/False whether `name` is an exact-case entry of directory `parent` (None if it cannot be listed)."""
    try:
        with os.scandir(parent) as it:
            for n, e in enumerate(it):
                if e.name == name:
                    return True
                if n >= 65536:
                    return None
    except OSError:
        return None
    return False


def _real_components_ok(p):
    """Every component exists, is not a symlink, every non-leaf is a directory and every component has the exact
    case of its parent's listing (a case-insensitive APFS match of a wrong-case name is refused)."""
    for cur, part in _components(p):
        st = os.lstat(cur)
        if stat.S_ISLNK(st.st_mode):
            raise OSError("symlink component")
        if cur != p and not stat.S_ISDIR(st.st_mode):
            raise OSError("non-directory component")
        if _listing_has(_parent(cur), part) is False:
            raise OSError("wrong case")


def _read_capped(fd, cap):
    """Read until EOF or cap + 1 bytes (a short read never hides an over-cap file)."""
    parts = []
    got = 0
    while got <= cap:
        b = os.read(fd, min(READ_CHUNK, cap + 1 - got))
        if not b:
            break
        parts.append(b)
        got += len(b)
    return b"".join(parts)


def read_input(p, flag, cap):
    """Read a small input file: no symlink component, regular file, exactly one link, size cap. Refusal otherwise."""
    check_path(p, flag)
    try:
        _real_components_ok(p)
        fd = os.open(p, _O_RD)
    except OSError:
        raise Refusal("%s must be an existing readable regular file without symlinks" % flag) from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise Refusal("%s must be a regular file with one link" % flag)
        if st.st_size > cap:
            raise Refusal("%s is over its size cap" % flag)
        data = _read_capped(fd, cap)
    except OSError:
        raise Refusal("%s is unreadable" % flag) from None
    finally:
        os.close(fd)
    if len(data) > cap:
        raise Refusal("%s is over its size cap" % flag)
    return data


def _here(rel):
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *rel.split("/"))


def _check_read_doc(read):
    """`read_doc` is None (read the real files) or a callable; anything else (False, "", 0, [], 123) is refused."""
    if read is not None and not callable(read):
        raise Refusal("read_doc must be callable")


def doc_findings(read=None):
    """DOC_DRIFT findings: the frozen docs and the v5.2.1 renderer must still carry the pinned names, hashes, voice and
    cue-33 constants this tool embeds. A `read` hook fails closed: any exception it raises, or any result that is
    not exact `bytes` of at most DOC_CAP, is recorded as DOC_DRIFT "unreadable"."""
    _check_read_doc(read)
    out = []
    for rel, needles in DOC_NEEDLES:
        try:
            if read is not None:
                try:
                    data = read(rel)
                except Exception:
                    data = None
                if type(data) is not bytes or len(data) > DOC_CAP:
                    raise OSError("unreadable doc")
            else:
                data = _read_doc(_here(rel))
            text = data.decode("utf-8")
        except (OSError, UnicodeDecodeError, Refusal):
            out.append({"code": "DOC_DRIFT", "file": rel, "detail": "unreadable"})
            continue
        for nd in needles:
            if text.find(nd) < 0:
                out.append({"code": "DOC_DRIFT", "file": rel, "detail": "missing pinned text: " + nd})
    return out


def _read_doc(p):
    fd = os.open(p, _O_RD)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > DOC_CAP:
            raise OSError("bad doc")
        data = _read_capped(fd, DOC_CAP)
        if len(data) > DOC_CAP:
            raise OSError("bad doc")
        return data
    finally:
        os.close(fd)


# ------------------------------------------------------------------------------------------------ Kokoro probe

_MISSING_CAUSES = frozenset(("MODEL_DIR_MISSING", "FILE_MISSING", "FILE_WRONG_CASE"))
_UNREADABLE_CAUSES = frozenset(("MODEL_DIR_SYMLINK", "MODEL_DIR_NOT_A_DIRECTORY", "MODEL_DIR_UNREADABLE",
                                "MODEL_DIR_WRONG_CASE", "MODEL_DIR_TOO_MANY_ENTRIES", "MODEL_DIR_RACE",
                                "FILE_SYMLINK", "FILE_NOT_REGULAR", "FILE_HARDLINK", "FILE_OVERSIZE",
                                "FILE_UNREADABLE", "FILE_RACE", "FILE_SIZE_CHANGED"))


def _safe_name(n):
    return n.encode("ascii", "backslashreplace").decode("ascii")[:120]


def _hash_fd(fd, cap):
    h = hashlib.sha256()
    got = 0
    while True:
        b = os.read(fd, READ_CHUNK)
        if not b:
            break
        got += len(b)
        if got > cap:
            return None, got
        h.update(b)
    return h.hexdigest(), got


def probe_model_dir(path, pins=FROZEN_PINS):
    """Diagnose a candidate Kokoro weight directory without following links, blocking on FIFOs or raising on
    permission errors. Returns {'verdict', 'causes', 'files', 'unexpected', 'weights_bytes'}. The path passes the
    same lexical rules as --model-dir first (Refusal otherwise)."""
    check_path(path, "--model-dir")
    causes = []
    files = []
    unexpected = []
    total = 0

    def done():
        return _verdict(causes, files, unexpected, total)

    for cur, part in _components(path):
        try:
            st = os.lstat(cur)
        except (FileNotFoundError, NotADirectoryError):
            causes.append("MODEL_DIR_MISSING")
            return done()
        except OSError:
            causes.append("MODEL_DIR_UNREADABLE")
            return done()
        if stat.S_ISLNK(st.st_mode):
            causes.append("MODEL_DIR_SYMLINK")
            return done()
        if not stat.S_ISDIR(st.st_mode):
            causes.append("MODEL_DIR_NOT_A_DIRECTORY")
            return done()
        has = _listing_has(_parent(cur), part)
        if has is False:
            causes.append("MODEL_DIR_WRONG_CASE")
            return done()
    try:
        dfd = os.open(path, _O_DIR)
    except OSError:
        causes.append("MODEL_DIR_UNREADABLE")
        return done()
    try:
        dst = os.fstat(dfd)
        if not stat.S_ISDIR(dst.st_mode) or (dst.st_ino, dst.st_dev) != (st.st_ino, st.st_dev):
            causes.append("MODEL_DIR_RACE")
            return done()
        names = []
        try:
            with os.scandir(dfd) as it:
                for e in it:
                    names.append(e.name)
                    if len(names) > MAX_DIR_ENTRIES:
                        causes.append("MODEL_DIR_TOO_MANY_ENTRIES")
                        return done()
        except OSError:
            causes.append("MODEL_DIR_UNREADABLE")
            return done()
        present = set(names)
        pinned = set(n for n, _h, _c in pins)
        folded = {}
        for n in names:
            folded.setdefault(n.casefold(), n)
        for n in sorted(present - pinned):
            unexpected.append(_safe_name(n))
        for name, want, cap in pins:
            rec = {"name": name, "pinned_sha12": want[:12]}
            files.append(rec)
            if name not in present:
                if name.casefold() in folded:
                    rec["state"] = "FILE_WRONG_CASE"
                else:
                    rec["state"] = "FILE_MISSING"
                causes.append(rec["state"])
                continue
            try:
                fst = os.lstat(name, dir_fd=dfd)
            except FileNotFoundError:
                rec["state"] = "FILE_MISSING"
                causes.append("FILE_MISSING")
                continue
            except OSError:
                # e.g. a mode 0o444 directory: listable (r) but not searchable (no x), so lstat is EACCES.
                rec["state"] = "FILE_UNREADABLE"
                causes.append("FILE_UNREADABLE")
                continue
            if stat.S_ISLNK(fst.st_mode):
                rec["state"] = "FILE_SYMLINK"
            elif not stat.S_ISREG(fst.st_mode):
                rec["state"] = "FILE_NOT_REGULAR"
            elif fst.st_nlink != 1:
                rec["state"] = "FILE_HARDLINK"
            elif fst.st_size > cap:
                rec["state"] = "FILE_OVERSIZE"
            if "state" in rec:
                causes.append(rec["state"])
                continue
            try:
                ffd = os.open(name, _O_RD, dir_fd=dfd)
            except OSError:
                rec["state"] = "FILE_UNREADABLE"
                causes.append("FILE_UNREADABLE")
                continue
            try:
                g = os.fstat(ffd)
                if (not stat.S_ISREG(g.st_mode) or g.st_nlink != 1
                        or (g.st_ino, g.st_dev) != (fst.st_ino, fst.st_dev)):
                    rec["state"] = "FILE_RACE"
                else:
                    digest, got = _hash_fd(ffd, cap)
                    if digest is None or got != g.st_size:
                        rec["state"] = "FILE_SIZE_CHANGED"
                    else:
                        rec["bytes"] = got
                        rec["sha12"] = digest[:12]
                        total += got
                        rec["state"] = "FILE_OK" if digest == want else "FILE_HASH_MISMATCH"
            except OSError:
                rec["state"] = "FILE_UNREADABLE"
            finally:
                os.close(ffd)
            if rec["state"] != "FILE_OK":
                causes.append(rec["state"])
    finally:
        os.close(dfd)
    return done()


def _verdict(causes, files, unexpected, total):
    cs = sorted(set(causes))
    if total > WEIGHTS_BUDGET_BYTES:
        cs.append("WEIGHTS_OVER_BUDGET")
    if any(c in _MISSING_CAUSES for c in cs):
        v = V_MISSING
    elif any(c in _UNREADABLE_CAUSES or c == "WEIGHTS_OVER_BUDGET" for c in cs):
        v = V_UNREADABLE
    elif cs:
        v = V_MISMATCH
    else:
        v = V_VERIFIED
    return {"verdict": v, "causes": cs, "files": files, "unexpected": unexpected[:32],
            "unexpected_count": len(unexpected), "weights_bytes": total}


def recovery_steps(probe, pins=FROZEN_PINS):
    """Deterministic offline recovery instructions (this tool downloads nothing)."""
    v = probe["verdict"]
    cs = set(probe["causes"])
    steps = []
    if v == V_VERIFIED:
        return ["No recovery needed: all %d pinned files verified; run verify-rerender-readiness next." % len(pins)]
    steps.append("Owner action, outside this tool: obtain the pinned files once from the sources in "
                 "docs/v521_render_qa_runbook.md (this preflight never downloads and never substitutes a voice).")
    if cs & set(("MODEL_DIR_MISSING", "MODEL_DIR_NOT_A_DIRECTORY", "MODEL_DIR_SYMLINK", "MODEL_DIR_WRONG_CASE",
                 "MODEL_DIR_UNREADABLE", "MODEL_DIR_RACE", "MODEL_DIR_TOO_MANY_ENTRIES")):
        steps.append("Create a fresh real directory (absolute path, exact case, no symlink in any component, "
                     "readable by you) outside every git checkout and pass it as --model-dir.")
    for name, want, cap in pins:
        steps.append("Place %s as a plain regular file (one link, mode 0644, at most %d bytes) with SHA-256 %s."
                     % (name, cap, want))
    if cs & set(("FILE_SYMLINK", "FILE_HARDLINK", "FILE_NOT_REGULAR")):
        steps.append("Replace symlinks, hard links, FIFOs or directories with a real copy of the file.")
    if "FILE_UNREADABLE" in cs:
        steps.append("Make the file readable (chmod 0644); permission errors are reported, never bypassed.")
    if "FILE_WRONG_CASE" in cs or probe.get("unexpected_count"):
        steps.append("Rename files to the exact pinned names; extra files are listed under 'unexpected'.")
    if "FILE_HASH_MISMATCH" in cs or "FILE_SIZE_CHANGED" in cs:
        steps.append("A hash mismatch means a different or truncated file: re-copy it, never edit pins.")
    steps.append("Keep the three files under %d bytes in total (< 150 MB); hashing streams %d-byte chunks."
                 % (WEIGHTS_BUDGET_BYTES, READ_CHUNK))
    steps.append("Re-run diagnose-kokoro-dir until it reports %s; the video stays %s until then."
                 % (V_VERIFIED, MP4_HOLD))
    return steps


def parse_expected_sums(data):
    """{name: 64-hex} for exactly the three pinned names -> pins tuple (Malformed otherwise)."""
    v = strict_json(data, SUMS_CAP)
    if type(v) is not dict or set(v) != set(n for n, _h, _c in FROZEN_PINS):
        raise Malformed("expected sums must name exactly the 3 pinned files")
    out = []
    for name, _want, cap in FROZEN_PINS:
        h = v[name]
        if type(h) is not str or len(h) != 64 or not set(h) <= _HEX:
            raise Malformed("expected sum must be 64 lowercase hex")
        out.append((name, h, cap))
    return tuple(out)


def diagnose(model_dir, sums_data=None, read_doc=None):
    check_path(model_dir, "--model-dir")
    _check_read_doc(read_doc)
    pins = FROZEN_PINS
    if sums_data is not None:
        try:
            pins = parse_expected_sums(sums_data)
        except Malformed as e:
            raise Refusal("--expected-sums: %s" % e) from None
    frozen = pins == FROZEN_PINS
    probe = probe_model_dir(model_dir, pins)
    docs = doc_findings(read_doc)
    status = probe["verdict"]
    if status == V_VERIFIED and docs:
        status = V_DOC_DRIFT
    rep = {"command": "diagnose-kokoro-dir", "schema": SCHEMA, "item": ITEM, "status": status,
           "probe": probe, "pins": "FROZEN_V521" if frozen else "EXPECTED_SUMS_CUSTOM",
           "render_eligible": bool(frozen and status == V_VERIFIED and not docs), "doc_findings": docs,
           "recovery": recovery_steps(probe, pins), "voice": KOKORO_VOICE, "online_weights": ONLINE_WEIGHTS,
           "video": MP4_HOLD, "downloads": 0, "tts_inference": 0, "ffmpeg": 0}
    return rep, (0 if status == V_VERIFIED else 1)


# --------------------------------------------------------------------------------------------- SRT and cue 33

def _ts(s):
    if (len(s) != 12 or s[2] != ":" or s[5] != ":" or s[8] != ","
            or not set(s[0:2] + s[3:5] + s[6:8] + s[9:12]) <= _DIGITS):
        raise Malformed("bad timestamp")
    h, m, sec, ms = int(s[0:2]), int(s[3:5]), int(s[6:8]), int(s[9:12])
    if m > 59 or sec > 59:
        raise Malformed("bad timestamp")
    return ((h * 60 + m) * 60 + sec) * 1000 + ms


def parse_srt(data):
    """Strict ASCII LF SRT -> [(index, start_ms, end_ms, [lines])]."""
    if type(data) is not bytes:
        raise Malformed("not bytes")
    if len(data) > SRT_CAP:
        raise Malformed("over size cap")
    if data.translate(None, _SRT_ALLOWED):
        raise Malformed("non-printable or non-ASCII byte")
    if not data.endswith(b"\n") or data.endswith(b"\n\n") or data.startswith(b"\n"):
        raise Malformed("bad framing")
    if data.find(b"\n\n\n") >= 0:
        raise Malformed("blank run")
    blocks = data[:-1].decode("ascii").split("\n\n")
    if len(blocks) > 4096:
        raise Malformed("too many cues")
    cues = []
    for i, b in enumerate(blocks, 1):
        lines = b.split("\n")
        if len(lines) < 3 or len(lines) > 4:
            raise Malformed("cue %d line count" % i)
        if lines[0] != str(i):
            raise Malformed("cue %d index" % i)
        t = lines[1]
        if len(t) != 29 or t[12:17] != " --> ":
            raise Malformed("cue %d timing" % i)
        a, z = _ts(t[:12]), _ts(t[17:])
        for ln in lines[2:]:
            if not ln or len(ln) > 42 or ln != ln.strip(" ") or ln.find("  ") >= 0:
                raise Malformed("cue %d text" % i)
        cues.append((i, a, z, lines[2:]))
    return cues


def srt_findings(cues):
    out = []
    prev = 0
    for i, a, z, _t in cues:
        if z <= a:
            out.append("SRT_ORDER")
        if a < prev:
            out.append("SRT_OVERLAP")
        prev = z
    if len(cues) != CUE_COUNT:
        out.append("SRT_CUE_COUNT")
        return sorted(set(out))
    last = cues[-1][2]
    if last != TOTAL_MS or last > FROZEN_CAP_MS or last > SPEC_CAP_MS:
        out.append("SRT_DURATION")
    c32, c33 = cues[31], cues[32]
    if (c32[1], c32[2]) != CUE32_AFTER or (c33[1], c33[2]) != CUE33_AFTER:
        out.append("CUE33_NOT_PATCHED")
    if c33[2] - c33[1] < MIN_MARGIN_MS:
        out.append("CUE33_MARGIN")
    if len(" ".join(c33[3]).split(" ")) < 3:
        out.append("CUE33_ORPHAN")
    return sorted(set(out))


def _exact_keys(d):
    for k in d:
        if type(k) is not str:
            return False
    return True


def _get(d, *keys):
    """Walk exact-`str`-keyed dicts only, so a direct API caller's {StrSub(k): v} cannot stand in for {k: v}."""
    for k in keys:
        if type(d) is not dict or not _exact_keys(d) or k not in d:
            return None
        d = d[k]
    return d


def _is_int(x, want):
    return type(x) is int and x == want


def _exact_str_eq(x, want):
    return type(x) is str and x == want


def plan_findings(plan, srt_sha, pinned=PATCHED_SRT_SHA256):
    out = []
    if type(plan) is not dict:
        return ["PLAN_SCHEMA"]
    if not _exact_str_eq(_get(plan, "kind"), "cue33-patch-plan") or not _is_int(_get(plan, "item"), 744):
        out.append("PLAN_SCHEMA")
    if not _is_int(_get(plan, "cue33", "before_ms"), CUE33_BEFORE_MS) or \
            not _is_int(_get(plan, "cue33", "after_ms"), CUE33_AFTER_MS):
        out.append("PLAN_CUE33")
    if not _is_int(_get(plan, "plan", "margin_ms"), CUE33_AFTER_MS):
        out.append("PLAN_MARGIN")
    if not _is_int(_get(plan, "totals", "cues"), CUE_COUNT):
        out.append("PLAN_CUE_COUNT")
    if not _is_int(_get(plan, "totals", "last_end_ms"), TOTAL_MS) or \
            not _is_int(_get(plan, "totals", "cap_ms"), FROZEN_CAP_MS):
        out.append("PLAN_DURATION")
    if not _exact_str_eq(_get(plan, "video", "status"), MP4_HOLD) or type(plan.get("video")) is not dict or \
            "video_link" not in plan["video"] or plan["video"]["video_link"] is not None:
        out.append("PLAN_MP4_HOLD")
    if not _exact_str_eq(_get(plan, "source", "pack_sums_sha12"), PACK_SUMS_SHA12):
        out.append("PLAN_SOURCE")
    ps = _get(plan, "patched_srt", "sha256")
    if not _exact_str_eq(ps, pinned) or not _exact_str_eq(ps, srt_sha):
        out.append("PLAN_SRT_SHA")
    return sorted(set(out))


def _check_bytes(x, flag):
    if type(x) is not bytes:
        raise Refusal("%s must be exact bytes" % flag)


def _exact_frozen_pins(pins):
    """Exact structure and exact element types are checked before any `==`, so no caller-defined __eq__ ever runs."""
    if type(pins) is not tuple or len(pins) != len(FROZEN_PINS):
        return False
    for row, want in zip(pins, FROZEN_PINS):
        if type(row) is not tuple or len(row) != 3:
            return False
        if type(row[0]) is not str or type(row[1]) is not str or type(row[2]) is not int:
            return False
        if row != want:
            return False
    return True


def readiness(model_dir, plan_data, srt_data, pins=FROZEN_PINS, read_doc=None):
    """Frozen pins only: any other `pins` value is refused, so this never reports READY on stub weights."""
    check_path(model_dir, "--model-dir")
    if pins is not FROZEN_PINS and not _exact_frozen_pins(pins):
        raise Refusal("readiness uses the frozen pins only")
    pins = FROZEN_PINS
    _check_read_doc(read_doc)
    _check_bytes(plan_data, "--plan")
    _check_bytes(srt_data, "--srt")
    findings = []
    plan_sha = hashlib.sha256(plan_data).hexdigest()
    srt_sha = hashlib.sha256(srt_data).hexdigest()
    if plan_sha != PLAN_SHA256:
        findings.append("PLAN_PIN")
    if srt_sha != PATCHED_SRT_SHA256:
        findings.append("SRT_PIN")
    try:
        plan = strict_json(plan_data, PLAN_CAP)
        findings += plan_findings(plan, srt_sha)
    except Malformed:
        findings.append("PLAN_MALFORMED")
    try:
        findings += srt_findings(parse_srt(srt_data))
    except Malformed:
        findings.append("SRT_FORMAT")
    docs = doc_findings(read_doc)
    if docs:
        findings.append("DOC_DRIFT")
    findings = sorted(set(findings))
    probe = probe_model_dir(model_dir, pins)
    kok = probe["verdict"]
    if findings:
        status = R_HOLD_CUE33
    elif kok != V_VERIFIED:
        status = R_HOLD_KOKORO
    else:
        status = R_READY
    video = "MP4_NOT_RENDERED_OWNER_RENDER_PENDING" if status == R_READY else MP4_HOLD
    rep = {"command": "verify-rerender-readiness", "schema": SCHEMA, "item": ITEM, "status": status,
           "findings": findings, "doc_findings": docs, "kokoro": kok, "probe": probe,
           "recovery": recovery_steps(probe, pins),
           "cue33": {"before_ms": CUE33_BEFORE_MS, "after_ms": CUE33_AFTER_MS, "cues": CUE_COUNT,
                     "total_ms": TOTAL_MS, "frozen_cap_ms": FROZEN_CAP_MS, "spec_cap_ms": SPEC_CAP_MS,
                     "plan_sha12": plan_sha[:12], "srt_sha12": srt_sha[:12]},
           "memory_guard": {"weights_bytes": probe["weights_bytes"], "budget_bytes": WEIGHTS_BUDGET_BYTES,
                            "read_chunk_bytes": READ_CHUNK,
                            "ok": probe["weights_bytes"] <= WEIGHTS_BUDGET_BYTES},
           "video": video, "online_weights": ONLINE_WEIGHTS, "voice": KOKORO_VOICE,
           "remaining_owner_steps": ["render with Kokoro in an owner venv", "listen once end to end",
                                     "cross-model blind review of the MP4"],
           "downloads": 0, "tts_inference": 0, "ffmpeg": 0}
    return rep, (0 if status == R_READY else 1)


# --------------------------------------------------------------------------------------------------------- CLI

COMMANDS = {
    "diagnose-kokoro-dir": (("--model-dir",), ("--expected-sums",)),
    "verify-rerender-readiness": (("--model-dir", "--plan", "--srt"), ()),
    "simulate-recovery-matrix": ((), ("--fs-dir",)),
    "redos-bench": ((), ()),
}


def parse_args(argv):
    if type(argv) is not list or any(type(a) is not str for a in argv):
        raise Refusal("arguments must be strings")
    if not argv:
        raise Refusal("missing command")
    if "--help" in argv or "-h" in argv:
        raise Refusal("there is no --help; see the module docstring")
    cmd = argv[0]
    if cmd not in COMMANDS:
        raise Refusal("unknown command")
    req, opt = COMMANDS[cmd]
    rest = argv[1:]
    if len(rest) % 2:
        raise Refusal("every flag needs exactly one value")
    got = {}
    for i in range(0, len(rest), 2):
        f, v = rest[i], rest[i + 1]
        if f not in req and f not in opt:
            raise Refusal("unknown flag")
        if f in got:
            raise Refusal("duplicate flag")
        if not v:
            raise Refusal("empty value")
        got[f] = v
    for f in req:
        if f not in got:
            raise Refusal("missing required flag")
    return cmd, got


def run_cli(argv, out=None, err=None):
    out = out or sys.stdout
    err = err or sys.stderr
    try:
        cmd, a = parse_args(argv)
        if cmd == "diagnose-kokoro-dir":
            sums = None
            if "--expected-sums" in a:
                sums = read_input(a["--expected-sums"], "--expected-sums", SUMS_CAP)
            rep, rc = diagnose(a["--model-dir"], sums)
        elif cmd == "verify-rerender-readiness":
            check_path(a["--model-dir"], "--model-dir")
            plan = read_input(a["--plan"], "--plan", PLAN_CAP)
            srt = read_input(a["--srt"], "--srt", SRT_CAP)
            rep, rc = readiness(a["--model-dir"], plan, srt)
        elif cmd == "simulate-recovery-matrix":
            rep, rc = simulate_matrix(a.get("--fs-dir"))
        else:
            rep, rc = redos_bench()
        text = dumps(rep)
    except Refusal as e:
        err.write("error: %s\n" % _safe_name(str(e)))
        return 2
    except (Malformed, OSError, ValueError, TypeError, ArithmeticError, RecursionError, MemoryError) as e:
        err.write("error: refused (%s)\n" % type(e).__name__)
        return 2
    out.write(text + "\n")
    return rc


# ------------------------------------------------------------------------------------------- recovery matrix

_STUB = {KOKORO_ONNX: b"stub-onnx-not-a-model\n", KOKORO_VOICES: b"stub-voices-not-a-model\n",
         KOKORO_CONFIG: b"{\"stub\": true}\n"}
STUB_PINS = tuple((n, hashlib.sha256(_STUB[n]).hexdigest(), c) for n, _h, c in FROZEN_PINS)


def _synthetic_srt(c33=CUE33_AFTER, count=CUE_COUNT, total=TOTAL_MS, c33_text="a pilot runs."):
    """35 synthetic cues on a fixed grid with cue 32/33 at the patched times (not the real narration)."""
    cues = []
    t = 0
    step = 163500 // 31
    for i in range(1, 32):
        a = (i - 1) * step
        cues.append((a, a + step - 100, "synthetic cue %d" % i))
    cues.append((163500, c33[0], "synthetic cue 32"))
    cues.append((c33[0], c33[1], c33_text))
    cues.append((c33[1], 171500, "synthetic cue 34"))
    cues.append((171500, total, "synthetic cue 35"))
    cues = cues[:count] if count <= len(cues) else cues + [(total + 10 * k, total + 10 * k + 5, "x")
                                                         for k in range(count - len(cues))]
    parts = []
    for i, (a, z, txt) in enumerate(cues, 1):
        parts.append("%d\n%s --> %s\n%s\n" % (i, _fmt(a), _fmt(z), txt))
        t = z
    return "\n".join(parts).encode("ascii")


def _fmt(ms):
    h, r = divmod(ms, 3600000)
    m, r = divmod(r, 60000)
    s, r = divmod(r, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, r)


def _synthetic_plan(srt_sha, **over):
    p = {"kind": "cue33-patch-plan", "item": 744, "cue33": {"before_ms": 313, "after_ms": 1000},
         "plan": {"margin_ms": 1000}, "totals": {"cues": 35, "last_end_ms": 174500, "cap_ms": 175000},
         "video": {"status": MP4_HOLD, "video_link": None}, "source": {"pack_sums_sha12": PACK_SUMS_SHA12},
         "patched_srt": {"sha256": srt_sha}}
    for k, v in over.items():
        sect, _, key = k.partition("__")
        if key:
            p[sect][key] = v
        else:
            p[sect] = v
    return p


def _pure_scenarios():
    """(name, expected, actual) rows that need no filesystem."""
    rows = []
    srt = _synthetic_srt()
    sha = hashlib.sha256(srt).hexdigest()

    def pf(**over):
        return plan_findings(_synthetic_plan(sha, **over), sha, sha)

    def sf(data):
        try:
            return srt_findings(parse_srt(data))
        except Malformed:
            return ["SRT_FORMAT"]

    def jm(data, cap=PLAN_CAP):
        try:
            strict_json(data, cap)
            return "OK"
        except Malformed:
            return "MALFORMED"

    def tm(obj):
        try:
            check_tree(obj)
            return "OK"
        except Malformed:
            return "MALFORMED"

    rows.append(("srt_valid_synthetic", [], sf(srt)))
    rows.append(("srt_cue_count_34", ["SRT_CUE_COUNT"], sf(_synthetic_srt(count=34))))
    rows.append(("srt_cue_count_36", ["SRT_CUE_COUNT"], sf(_synthetic_srt(count=36))))
    rows.append(("srt_cue33_unpatched_313", ["CUE33_MARGIN", "CUE33_NOT_PATCHED"],
                 sf(_synthetic_srt(c33=(168687, 169000)))))
    rows.append(("srt_cue33_margin_400", ["CUE33_MARGIN", "CUE33_NOT_PATCHED"],
                 sf(_synthetic_srt(c33=(168600, 169000)))))
    rows.append(("srt_total_over_frozen_cap", ["SRT_DURATION"], sf(_synthetic_srt(total=175500))))
    rows.append(("srt_total_over_spec_cap", ["SRT_DURATION"], sf(_synthetic_srt(total=180500))))
    rows.append(("srt_total_drift_short", ["SRT_DURATION"], sf(_synthetic_srt(total=174000))))
    rows.append(("srt_cue33_orphan_word", ["CUE33_ORPHAN"], sf(_synthetic_srt(c33_text="runs."))))
    rows.append(("srt_crlf", ["SRT_FORMAT"], sf(srt.replace(b"\n", b"\r\n"))))
    rows.append(("srt_control_byte", ["SRT_FORMAT"], sf(srt.replace(b"synthetic cue 1\n", b"synthetic\x01cue 1\n"))))
    rows.append(("srt_non_ascii", ["SRT_FORMAT"], sf(srt.replace(b"cue 2\n", b"cu\xc3\xa9 2\n"))))
    rows.append(("srt_no_final_lf", ["SRT_FORMAT"], sf(srt[:-1])))
    rows.append(("srt_double_space", ["SRT_FORMAT"], sf(srt.replace(b"synthetic cue 3\n", b"synthetic  cue 3\n"))))
    rows.append(("srt_line_43_chars", ["SRT_FORMAT"], sf(srt.replace(b"synthetic cue 4\n", b"x" * 43 + b"\n"))))
    rows.append(("srt_bad_index", ["SRT_FORMAT"], sf(srt.replace(b"\n5\n", b"\n6\n", 1))))
    rows.append(("srt_bad_minutes", ["SRT_FORMAT"], sf(srt.replace(b"00:00:00,000", b"00:61:00,000", 1))))
    rows.append(("srt_over_cap", ["SRT_FORMAT"], sf(b"1\n" * 40000)))
    rows.append(("plan_valid", [], pf()))
    rows.append(("plan_cue33_before_drift", ["PLAN_CUE33"], pf(cue33__before_ms=300)))
    rows.append(("plan_cue33_after_drift", ["PLAN_CUE33"], pf(cue33__after_ms=900)))
    rows.append(("plan_cue33_bool_as_int", ["PLAN_CUE33"], pf(cue33__after_ms=True)))
    rows.append(("plan_cue33_float", ["PLAN_CUE33"], pf(cue33__after_ms=1000.0)))
    rows.append(("plan_margin_drift", ["PLAN_MARGIN"], pf(plan__margin_ms=500)))
    rows.append(("plan_cue_count_drift", ["PLAN_CUE_COUNT"], pf(totals__cues=34)))
    rows.append(("plan_total_drift", ["PLAN_DURATION"], pf(totals__last_end_ms=175500)))
    rows.append(("plan_cap_drift", ["PLAN_DURATION"], pf(totals__cap_ms=180000)))
    rows.append(("plan_mp4_link_set", ["PLAN_MP4_HOLD"], pf(video__video_link="https://example.invalid/v")))
    rows.append(("plan_mp4_link_omitted", ["PLAN_MP4_HOLD"], pf(video={"status": MP4_HOLD})))
    rows.append(("plan_mp4_status_drift", ["PLAN_MP4_HOLD"], pf(video__status="MP4_READY")))
    rows.append(("plan_source_drift", ["PLAN_SOURCE"], pf(source__pack_sums_sha12="000000000000")))
    rows.append(("plan_srt_sha_drift", ["PLAN_SRT_SHA"], pf(patched_srt__sha256="0" * 64)))
    rows.append(("plan_not_object", ["PLAN_SCHEMA"], plan_findings([], sha, sha)))
    rows.append(("plan_kind_drift", ["PLAN_SCHEMA"], pf(kind="other")))
    rows.append(("json_valid_small", "OK", jm(b"{\"a\": [1, 2.5, \"x\", null, true]}")))
    rows.append(("json_duplicate_key", "MALFORMED", jm(b"{\"a\": 1, \"a\": 2}")))
    rows.append(("json_nan", "MALFORMED", jm(b"{\"a\": NaN}")))
    rows.append(("json_float_overflow", "MALFORMED", jm(b"{\"a\": -1e1000}")))
    rows.append(("json_lone_surrogate", "MALFORMED", jm(b"{\"a\": \"\\ud800\"}")))
    rows.append(("json_lone_surrogate_key", "MALFORMED", jm(b"{\"\\udc00\": 1}")))
    rows.append(("json_int_65_digits", "MALFORMED", jm(b"[" + b"9" * 65 + b"]")))
    rows.append(("json_int_64_digits", "OK", jm(b"[" + b"9" * 64 + b"]")))
    rows.append(("json_depth_65", "MALFORMED", jm(b"[" * 65 + b"]" * 65)))
    rows.append(("json_depth_64", "OK", jm(b"[" * 64 + b"]" * 64)))
    rows.append(("json_over_cap", "MALFORMED", jm(b" " * (PLAN_CAP + 1))))
    rows.append(("json_not_utf8", "MALFORMED", jm(b"[\"\xff\"]")))
    rows.append(("tree_bool_ok", "OK", tm([True, False, None])))
    rows.append(("tree_int_10e64", "MALFORMED", tm([10 ** 64])))
    rows.append(("tree_int_neg_64_digits", "OK", tm([-(10 ** 64 - 1)])))
    rows.append(("tree_str_subclass", "MALFORMED", tm([type("S", (str,), {})("x")])))
    rows.append(("tree_dict_subclass", "MALFORMED", tm([type("D", (dict,), {})()])))
    rows.append(("tree_cycle", "MALFORMED", tm(_cycle())))
    rows.append(("tree_dag_depth_17", "MALFORMED", tm(_dag(17))))
    rows.append(("tree_dag_depth_10", "OK", tm(_dag(10))))
    rows.append(("tree_wide_16384", "MALFORMED", tm([0] * 16384)))
    rows.append(("tree_int_key", "MALFORMED", tm({1: 2})))
    rows.append(("sums_valid_frozen", "OK", _sums_case(dict((n, h) for n, h, _c in FROZEN_PINS))))
    rows.append(("sums_extra_key", "MALFORMED", _sums_case(dict([(n, h) for n, h, _c in FROZEN_PINS]
                                                                 + [("x.bin", "0" * 64)]))))
    rows.append(("sums_upper_hex", "MALFORMED", _sums_case(dict((n, h.upper()) for n, h, _c in FROZEN_PINS))))
    rows.append(("verdict_missing_wins", V_MISSING, _verdict(["FILE_MISSING", "FILE_HASH_MISMATCH"], [], [], 0)
                 ["verdict"]))
    rows.append(("verdict_unreadable", V_UNREADABLE, _verdict(["FILE_HARDLINK", "FILE_HASH_MISMATCH"], [], [], 0)
                 ["verdict"]))
    rows.append(("verdict_mismatch", V_MISMATCH, _verdict(["FILE_HASH_MISMATCH"], [], [], 0)["verdict"]))
    rows.append(("verdict_over_budget", V_UNREADABLE, _verdict([], [], [], WEIGHTS_BUDGET_BYTES + 1)["verdict"]))
    rows.append(("verdict_verified", V_VERIFIED, _verdict([], [], [], 3)["verdict"]))
    rows.append(("recovery_deterministic", True, recovery_steps(_verdict(["FILE_MISSING"], [], [], 0))
                 == recovery_steps(_verdict(["FILE_MISSING"], [], [], 0))))
    rows.append(("recovery_no_download_verb", True,
                 all(s.find("never downloads") >= 0 or s.find("curl") < 0
                     for s in recovery_steps(_verdict(["FILE_MISSING"], [], [], 0)))))
    s_cls = type("S", (str,), {})
    rows.append(("plan_kind_str_subclass", ["PLAN_SCHEMA"], pf(kind=s_cls("cue33-patch-plan"))))
    rows.append(("plan_status_str_subclass", ["PLAN_MP4_HOLD"], pf(video__status=s_cls(MP4_HOLD))))
    rows.append(("plan_source_str_subclass", ["PLAN_SOURCE"], pf(source__pack_sums_sha12=s_cls(PACK_SUMS_SHA12))))
    rows.append(("plan_srt_sha_str_subclass", ["PLAN_SRT_SHA"], pf(patched_srt__sha256=s_cls(sha))))
    for name, p in (("none", None), ("empty", ""), ("root", "/"), ("relative", "rel/dir"),
                    ("str_subclass", s_cls("/private/tmp/x")), ("control", "/private/tmp/x\x07")):
        rows.append(("api_probe_refuse_" + name, "REFUSED", _api(probe_model_dir, p)))
        rows.append(("api_synthetic_refuse_" + name, "REFUSED", _api(readiness_synthetic, p, b"", b"")))
    nx = "/nonexistent-i751/m"
    rows.append(("api_readiness_plan_str", "REFUSED", _api(readiness, nx, "{}", b"")))
    rows.append(("api_readiness_srt_none", "REFUSED", _api(readiness, nx, b"{}", None)))
    rows.append(("api_readiness_plan_bytearray", "REFUSED", _api(readiness, nx, bytearray(b"{}"), b"")))
    rows.append(("api_readiness_stub_pins", "REFUSED", _api(readiness, nx, b"{}", b"", STUB_PINS)))
    rows.append(("api_synthetic_plan_str", "REFUSED", _api(readiness_synthetic, nx, "{}", b"")))
    # Delta-2: read_doc hook validation, exact-type pins before `==`, exact-str plan keys.
    rows.append(("api_readiness_read_doc_false", "REFUSED", _api(readiness, nx, b"{}", b"", FROZEN_PINS, False)))
    rows.append(("api_diagnose_read_doc_int", "REFUSED", _api(diagnose, nx, None, 123)))
    rows.append(("api_doc_findings_read_empty_list", "REFUSED", _api(doc_findings, [])))
    rows.append(("doc_hook_raises_unreadable", 3, len(doc_findings(_raise_value_error))))
    rows.append(("doc_hook_str_unreadable", 3, len(doc_findings(lambda rel: "text"))))
    rows.append(("api_readiness_pins_boom_eq", "REFUSED",
                 _api(readiness, nx, b"{}", b"", (_BoomEq(),) * len(FROZEN_PINS))))
    rows.append(("api_readiness_pins_str_subclass", "REFUSED",
                 _api(readiness, nx, b"{}", b"", tuple((s_cls(n), h, c) for n, h, c in FROZEN_PINS))))
    rows.append(("plan_str_subclass_key", ["PLAN_SOURCE"],
                 pf(source={s_cls("pack_sums_sha12"): PACK_SUMS_SHA12})))
    cjk = "\u4e2d" * 65536
    rows.append(("tree_shared_64k_cjk_x16382", "MALFORMED", tm([cjk] * 16382)))
    rows.append(("tree_shared_64k_ascii_x16382", "MALFORMED", tm(["a" * 65536] * 16382)))
    rows.append(("tree_dict_2k_shared_64k_cjk", "MALFORMED", tm(dict(("k%d" % i, cjk) for i in range(2000)))))
    rows.append(("tree_dag_12_over_64k_cjk", "MALFORMED", tm(_dag(12, [cjk]))))
    rows.append(("tree_chars_at_budget", "OK", tm(["a" * 65536] * 4)))
    rows.append(("tree_chars_over_budget_by_key", "MALFORMED", tm({"k": ["a" * 65536] * 4})))
    for name, argv in _REFUSALS:
        rows.append(("cli_refuse_" + name, 2, _cli_rc(argv)))
    for name, p in _BAD_PATHS:
        rows.append(("path_refuse_" + name, "REFUSED", _path_case(p)))
    return rows


def _cycle():
    a = []
    a.append(a)
    return a


def _dag(depth, node=None):
    node = [] if node is None else node
    for _i in range(depth):
        node = [node, node]
    return node


class _BoomEq(object):
    """A pins element whose __eq__ must never run (exact-type checks come first)."""

    def __eq__(self, other):
        raise RuntimeError("__eq__ invoked")

    __hash__ = object.__hash__


def _raise_value_error(rel):
    raise ValueError("hook failure for " + rel)


def _api(fn, *args):
    """Direct Python API call: 'REFUSED' on Refusal, 'ACCEPTED' otherwise, the exception name on anything else."""
    try:
        fn(*args)
        return "ACCEPTED"
    except Refusal:
        return "REFUSED"
    except Exception as e:  # noqa: BLE001 - recorded, never swallowed silently
        return type(e).__name__


def _sums_case(d):
    try:
        parse_expected_sums(json.dumps(d).encode("ascii"))
        return "OK"
    except Malformed:
        return "MALFORMED"


def _path_case(p):
    try:
        check_path(p, "--model-dir")
        return "ACCEPTED"
    except Refusal:
        return "REFUSED"


_REFUSALS = (
    ("empty", []), ("help", ["--help"]), ("h", ["-h"]), ("help_after_cmd", ["redos-bench", "--help"]),
    ("unknown_cmd", ["render"]), ("unknown_flag", ["redos-bench", "--x", "1"]),
    ("missing_value", ["diagnose-kokoro-dir", "--model-dir"]), ("missing_required", ["diagnose-kokoro-dir"]),
    ("duplicate_flag", ["diagnose-kokoro-dir", "--model-dir", "/a", "--model-dir", "/b"]),
    ("empty_value", ["diagnose-kokoro-dir", "--model-dir", ""]),
    ("relative_dir", ["diagnose-kokoro-dir", "--model-dir", "m"]),
    ("dotdot_dir", ["diagnose-kokoro-dir", "--model-dir", "/private/../m"]),
    ("readiness_missing_srt", ["verify-rerender-readiness", "--model-dir", "/m", "--plan", "/p"]),
    ("readiness_plan_missing_file", ["verify-rerender-readiness", "--model-dir", "/m", "--plan",
                                     "/nonexistent-i751/p.json", "--srt", "/nonexistent-i751/s.srt"]),
    ("sums_missing_file", ["diagnose-kokoro-dir", "--model-dir", "/m", "--expected-sums", "/nonexistent-i751/s"]),
    ("equals_form", ["diagnose-kokoro-dir", "--model-dir=/m"]),
    ("matrix_relative_fs", ["simulate-recovery-matrix", "--fs-dir", "rel"]),
    ("bench_extra_arg", ["redos-bench", "extra"]),
    ("non_ascii_dir", ["diagnose-kokoro-dir", "--model-dir", "/m\u00e9"]),
    ("control_dir", ["diagnose-kokoro-dir", "--model-dir", "/m\x07"]),
    ("trailing_slash", ["diagnose-kokoro-dir", "--model-dir", "/m/"]),
    ("double_slash", ["diagnose-kokoro-dir", "--model-dir", "//m"]),
)

_BAD_PATHS = (("root", "/"), ("dot", "/a/./b"), ("long", "/" + "a" * 1100), ("tab", "/a\tb"),
              ("surrogate", "/a\udc80"), ("del", "/a\x7f"))


class _Sink:
    def __init__(self):
        self.n = 0

    def write(self, s):
        self.n += len(s)


def _cli_rc(argv):
    o, e = _Sink(), _Sink()
    rc = run_cli(list(argv), o, e)
    return rc if o.n == 0 and e.n > 0 else -1


def _cli_rc_out(argv):
    o, e = _Sink(), _Sink()
    rc = run_cli(list(argv), o, e)
    return rc if o.n > 0 and e.n == 0 else -1


def _fs_scenarios(fs):
    """Real traps built and removed inside an empty --fs-dir; results never contain inode numbers or paths."""
    rows = []
    srt = _synthetic_srt()
    sha = hashlib.sha256(srt).hexdigest()
    plan = json.dumps(_synthetic_plan(sha)).encode("ascii")
    made = []

    def mk(rel, data=None, mode=None):
        p = os.path.join(fs, rel)
        if data is None:
            os.mkdir(p)
        else:
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
            try:
                os.write(fd, data)
            finally:
                os.close(fd)
        if mode is not None:
            os.chmod(p, mode)
        made.append(p)
        return p

    def stubs(d, skip=(), override=None):
        mk(d)
        for n in (KOKORO_ONNX, KOKORO_VOICES, KOKORO_CONFIG):
            if n in skip:
                continue
            mk(d + "/" + n, (override or {}).get(n, _STUB[n]))
        return os.path.join(fs, d)

    def pv(p, pins=STUB_PINS):
        r = probe_model_dir(p, pins)
        return [r["verdict"]] + r["causes"]

    def rd(p, srt_data=srt, plan_data=plan):
        return readiness_synthetic(p, plan_data, srt_data)

    try:
        rows.append(("fs_missing_dir", [V_MISSING, "MODEL_DIR_MISSING"], pv(os.path.join(fs, "nope"))))
        f = mk("file_as_dir", b"x")
        rows.append(("fs_file_as_dir", [V_UNREADABLE, "MODEL_DIR_NOT_A_DIRECTORY"], pv(f)))
        rows.append(("fs_file_parent", [V_UNREADABLE, "MODEL_DIR_NOT_A_DIRECTORY"], pv(f + "/sub")))
        good = stubs("good")
        rows.append(("fs_valid_stubs", [V_VERIFIED], pv(good)))
        rows.append(("fs_valid_stubs_frozen_pins_mismatch",
                     [V_MISMATCH, "FILE_HASH_MISMATCH"], pv(good, FROZEN_PINS)))
        os.symlink(good, os.path.join(fs, "link_dir"))
        made.append(os.path.join(fs, "link_dir"))
        rows.append(("fs_symlink_dir", [V_UNREADABLE, "MODEL_DIR_SYMLINK"], pv(os.path.join(fs, "link_dir"))))
        rows.append(("fs_symlink_parent", [V_UNREADABLE, "MODEL_DIR_SYMLINK"],
                     pv(os.path.join(fs, "link_dir", "x"))))
        upper = os.path.join(fs, "GOOD")
        insensitive = os.path.lexists(upper)
        rows.append(("fs_wrong_case_dir", [V_UNREADABLE, "MODEL_DIR_WRONG_CASE"] if insensitive
                     else [V_MISSING, "MODEL_DIR_MISSING"], pv(upper)))
        d = stubs("missing_onnx", skip=(KOKORO_ONNX,))
        rows.append(("fs_missing_onnx", [V_MISSING, "FILE_MISSING"], pv(d)))
        d = stubs("wrong_name", skip=(KOKORO_VOICES,))
        mk("wrong_name/voices-v1.0.npz", _STUB[KOKORO_VOICES])
        r = probe_model_dir(d, STUB_PINS)
        rows.append(("fs_wrong_file_name", [V_MISSING, "FILE_MISSING", 1], [r["verdict"]] + r["causes"]
                     + [r["unexpected_count"]]))
        d = stubs("wrong_case_file", skip=(KOKORO_CONFIG,))
        mk("wrong_case_file/Config.json", _STUB[KOKORO_CONFIG])
        rows.append(("fs_wrong_case_file", [V_MISSING, "FILE_WRONG_CASE"], pv(d)))
        d = stubs("corrupt_onnx", override={KOKORO_ONNX: b"corrupted"})
        rows.append(("fs_corrupt_onnx", [V_MISMATCH, "FILE_HASH_MISMATCH"], pv(d)))
        d = stubs("corrupt_voices", override={KOKORO_VOICES: b""})
        rows.append(("fs_corrupt_voices_empty", [V_MISMATCH, "FILE_HASH_MISMATCH"], pv(d)))
        d = stubs("fifo", skip=(KOKORO_VOICES,))
        os.mkfifo(os.path.join(d, KOKORO_VOICES))
        made.append(os.path.join(d, KOKORO_VOICES))
        rows.append(("fs_fifo_voices", [V_UNREADABLE, "FILE_NOT_REGULAR"], pv(d)))
        d = stubs("hardlink")
        os.link(os.path.join(d, KOKORO_CONFIG), os.path.join(fs, "hardlink_twin"))
        made.append(os.path.join(fs, "hardlink_twin"))
        rows.append(("fs_hardlink_config", [V_UNREADABLE, "FILE_HARDLINK"], pv(d)))
        d = stubs("symlink_file", skip=(KOKORO_ONNX,))
        os.symlink(os.path.join(good, KOKORO_ONNX), os.path.join(d, KOKORO_ONNX))
        made.append(os.path.join(d, KOKORO_ONNX))
        rows.append(("fs_symlink_file", [V_UNREADABLE, "FILE_SYMLINK"], pv(d)))
        d = stubs("dir_as_file", skip=(KOKORO_CONFIG,))
        mk("dir_as_file/" + KOKORO_CONFIG)
        rows.append(("fs_dir_as_file", [V_UNREADABLE, "FILE_NOT_REGULAR"], pv(d)))
        d = stubs("mode000")
        os.chmod(os.path.join(d, KOKORO_ONNX), 0)
        unreadable = [V_UNREADABLE, "FILE_UNREADABLE"] if os.geteuid() != 0 else [V_VERIFIED]
        rows.append(("fs_mode_000_file", unreadable, pv(d)))
        os.chmod(os.path.join(d, KOKORO_ONNX), 0o644)
        d = stubs("mode000dir")
        os.chmod(d, 0)
        r = pv(d)
        os.chmod(d, 0o755)
        rows.append(("fs_mode_000_dir", [V_UNREADABLE, "MODEL_DIR_UNREADABLE"] if os.geteuid() != 0
                     else [V_VERIFIED], r))
        d = stubs("mode444dir")
        os.chmod(d, 0o444)
        try:
            r = pv(d)
        finally:
            os.chmod(d, 0o700)
        rows.append(("fs_mode_444_dir", [V_UNREADABLE, "FILE_UNREADABLE"] if os.geteuid() != 0
                     else [V_VERIFIED], r))
        pfile = mk("plan.json", plan)
        sfile = mk("patched.srt", srt)
        sums = mk("sums.json", json.dumps(dict((n, h) for n, h, _c in STUB_PINS)).encode("ascii"))
        rows.append(("fs_cli_exact_case_sums_go", 0, _cli_rc_out(["diagnose-kokoro-dir", "--model-dir", good,
                                                                  "--expected-sums", sums])))
        rows.append(("fs_cli_wrong_case_sums", 2, _cli_rc(["diagnose-kokoro-dir", "--model-dir", good,
                                                            "--expected-sums", os.path.join(fs, "SUMS.JSON")])))
        rows.append(("fs_cli_wrong_case_plan", 2, _cli_rc(["verify-rerender-readiness", "--model-dir", good,
                                                            "--plan", os.path.join(fs, "PLAN.JSON"),
                                                            "--srt", sfile])))
        rows.append(("fs_cli_wrong_case_srt", 2, _cli_rc(["verify-rerender-readiness", "--model-dir", good,
                                                           "--plan", pfile, "--srt",
                                                           os.path.join(fs, "PATCHED.SRT")])))
        mk("case_fs")
        rows.append(("fs_wrong_case_fs_dir", "REFUSED", _api(_fs_dir_ok, os.path.join(fs, "CASE_FS"))))
        rows.append(("fs_exact_case_fs_dir", "ACCEPTED", _api(_fs_dir_ok, os.path.join(fs, "case_fs"))))
        rep, rc = diagnose(good, read_input(sums, "--expected-sums", SUMS_CAP), lambda rel: b"drifted")
        rows.append(("fs_diagnose_doc_drift_hold", [V_DOC_DRIFT, 1, False],
                     [rep["status"], rc, rep["render_eligible"]]))
        big = tuple((n, h, (4 if n == KOKORO_CONFIG else c)) for n, h, c in STUB_PINS)
        rows.append(("fs_oversize_file", [V_UNREADABLE, "FILE_OVERSIZE"], pv(good, big)))
        rows.append(("fs_readiness_ready_stubs", [R_READY, "MP4_NOT_RENDERED_OWNER_RENDER_PENDING"], rd(good)))
        rows.append(("fs_readiness_missing_keeps_hold", [R_HOLD_KOKORO, MP4_HOLD], rd(os.path.join(fs, "nope"))))
        rows.append(("fs_readiness_mismatch_keeps_hold", [R_HOLD_KOKORO, MP4_HOLD],
                     rd(os.path.join(fs, "corrupt_onnx"))))
        rows.append(("fs_readiness_cue33_drift_keeps_hold", [R_HOLD_CUE33, MP4_HOLD],
                     rd(good, srt_data=_synthetic_srt(c33=(168687, 169000)))))
    finally:
        for p in reversed(made):
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    os.chmod(p, 0o755)
                    os.rmdir(p)
                else:
                    os.unlink(p)
            except OSError:
                pass
    return rows


def readiness_synthetic(model_dir, plan_data, srt_data):
    """Readiness on synthetic stubs: same logic, but the stub pins and the synthetic SRT/plan pins stand in for the
    frozen ones (so a READY row here never means the real video can be rendered; the video stays MP4_HOLD_PENDING_KOKORO
    for any real render)."""
    check_path(model_dir, "--model-dir")
    _check_bytes(plan_data, "--plan")
    _check_bytes(srt_data, "--srt")
    srt_sha = hashlib.sha256(srt_data).hexdigest()
    findings = []
    try:
        plan = strict_json(plan_data, PLAN_CAP)
        findings += [f for f in plan_findings(plan, srt_sha) if f != "PLAN_SRT_SHA"]
        if not _exact_str_eq(_get(plan, "patched_srt", "sha256"), srt_sha):
            findings.append("PLAN_SRT_SHA")
    except Malformed:
        findings.append("PLAN_MALFORMED")
    try:
        findings += srt_findings(parse_srt(srt_data))
    except Malformed:
        findings.append("SRT_FORMAT")
    kok = probe_model_dir(model_dir, STUB_PINS)["verdict"]
    if findings:
        status = R_HOLD_CUE33
    elif kok != V_VERIFIED:
        status = R_HOLD_KOKORO
    else:
        status = R_READY
    return [status, "MP4_NOT_RENDERED_OWNER_RENDER_PENDING" if status == R_READY else MP4_HOLD]


def _fs_dir_ok(fs):
    check_path(fs, "--fs-dir")
    try:
        _real_components_ok(fs)
        st = os.lstat(fs)
        if not stat.S_ISDIR(st.st_mode) or os.listdir(fs):
            raise OSError("not empty")
    except OSError:
        raise Refusal("--fs-dir must be an existing empty real directory") from None
    return fs


def simulate_matrix(fs=None):
    if fs is not None:
        _fs_dir_ok(fs)
    rows = _pure_scenarios()
    if fs is not None:
        rows += _fs_scenarios(fs)
        left = os.listdir(fs)
        rows.append(("fs_dir_left_empty", [], left))
    bad = [n for n, want, got in rows if want != got]
    digest = hashlib.sha256(json.dumps([[n, w, g] for n, w, g in rows], sort_keys=True).encode("ascii")).hexdigest()
    rep = {"command": "simulate-recovery-matrix", "schema": SCHEMA, "item": ITEM,
           "status": "RECOVERY_MATRIX_GO" if not bad else "RECOVERY_MATRIX_HOLD", "scenarios": len(rows),
           "failed": bad, "digest": digest, "fs": fs is not None, "video": MP4_HOLD}
    return rep, (0 if not bad else 1)


# ------------------------------------------------------------------------------------------------- ReDoS bench

def _probes():
    k64 = 65536
    big_ints = "[" + ",".join(["1" * 64] * 900) + "]"
    srt_many = "\n".join("%d\n00:00:%02d,000 --> 00:00:%02d,500\nabc def ghi\n" % (i, i % 60, i % 60)
                         for i in range(1, 1300)).encode("ascii")
    deep_dict = "{\"a\":" * 70 + "1" + "}" * 70
    p = []

    def js(name, text, cap=PLAN_CAP):
        data = text.encode("utf-8", "surrogatepass") if type(text) is str else text
        p.append((name, lambda: _swallow(strict_json, data, cap)))

    js("json_64k_ints", big_ints[:k64 - 1] + "]" if len(big_ints) > k64 else big_ints)
    js("json_256k_over_cap", "[" + "1," * 131071 + "1]")
    js("json_64k_deep_open", "[" * (k64 - 1))
    js("json_deep_dict_70", deep_dict)
    js("json_64k_long_string", "\"" + "a" * (k64 - 2) + "\"")
    js("json_64k_escaped_surrogates", "[\"" + "\\ud800" * 10000 + "\"]")
    js("json_64k_digit_flood", "[" + "9" * (k64 - 2) + "]")
    js("json_64k_float_flood", "[1." + "9" * (k64 - 4) + "]")
    js("json_64k_dup_keys", "{" + ",".join("\"k\":1" for _ in range(9000)) + "}")
    js("json_64k_wide_list", "[" + "0," * 32766 + "0]")
    js("json_64k_whitespace", " " * k64)
    js("json_sums_4k", "{" + "\"a\":\"" + "f" * 4000 + "\"}", SUMS_CAP)
    p.append(("tree_dag_binary_25", lambda: _swallow(check_tree, _dag(25))))
    p.append(("tree_dag_binary_17", lambda: _swallow(check_tree, _dag(17))))
    chain = []
    for _i in range(2000):
        chain = [chain]
    p.append(("tree_chain_2000", lambda: _swallow(check_tree, chain)))
    wide = [[]] * 500000
    p.append(("tree_wide_500k_lists", lambda: _swallow(check_tree, wide)))
    ones = [1] * 500000
    p.append(("tree_wide_500k_ints", lambda: _swallow(check_tree, ones)))
    bigs = [10 ** 4299] * 500
    p.append(("tree_int_10e4299_x500", lambda: _swallow(check_tree, bigs)))
    huge = [10 ** 100000]
    p.append(("tree_int_10e100000", lambda: _swallow(check_tree, huge)))
    wd = dict(("k%d" % i, i) for i in range(16000))
    p.append(("tree_wide_dict_16000", lambda: _swallow(check_tree, wd)))
    sur = ["a" * 65535 + "\udc80"] * 4
    p.append(("tree_lone_surrogate_64k", lambda: _swallow(check_tree, sur)))
    sur_big = ["a" * 262143 + "\udc80"]
    p.append(("tree_long_string_256k", lambda: _swallow(check_tree, sur_big)))
    cjk = "\u4e2d" * 65536
    cjk_list = [cjk] * 16382
    p.append(("tree_shared_64k_cjk_x16382", lambda: _swallow(check_tree, cjk_list)))
    cjk_dict = dict(("k%d" % i, cjk) for i in range(2000))
    p.append(("tree_dict_2k_shared_64k_cjk", lambda: _swallow(check_tree, cjk_dict)))
    cjk_dag = _dag(12, [cjk])
    p.append(("tree_dag_12_over_64k_cjk", lambda: _swallow(check_tree, cjk_dag)))
    ascii_list = ["a" * 65536] * 16382
    p.append(("tree_shared_64k_ascii_x16382", lambda: _swallow(check_tree, ascii_list)))
    p.append(("srt_64k_many_cues", lambda: _swallow(parse_srt, srt_many)))
    p.append(("srt_256k_over_cap", lambda: _swallow(parse_srt, b"a" * 262144)))
    p.append(("srt_64k_one_line", lambda: _swallow(parse_srt, b"1\n00:00:00,000 --> 00:00:01,000\n"
                                                    + b"a" * 65000 + b"\n")))
    p.append(("srt_64k_control_flood", lambda: _swallow(parse_srt, b"\x01" * 65000)))
    p.append(("srt_64k_blank_blocks", lambda: _swallow(parse_srt, b"\n\n" * 32000)))
    p.append(("srt_64k_lf_flood", lambda: _swallow(parse_srt, b"a\n" * 32000)))
    p.append(("path_long_1100", lambda: _swallow(check_path, "/" + "a/" * 549 + "b", "--x")))
    p.append(("path_dots_1024", lambda: _swallow(check_path, "/" + "./" * 511 + "a", "--x")))
    p.append(("sums_parse_valid", lambda: _swallow(parse_expected_sums, json.dumps(
        dict((n, h) for n, h, _c in FROZEN_PINS)).encode("ascii"))))
    rep = {"k%d" % i: [i, "x" * 32, None, True, 1.5] for i in range(1500)}
    p.append(("dumps_report_1500", lambda: _swallow(dumps, rep)))
    p.append(("doc_find_256k", lambda: ("x" * 262144 + "`313 ms`").find("`175,000 ms`")))
    return p


def _swallow(fn, *args):
    try:
        fn(*args)
    except (Malformed, Refusal):
        pass


def _time(fn):
    walls, cpus = [], []
    for _i in range(3):
        c0, w0 = time.process_time(), time.perf_counter()
        fn()
        cpus.append(time.process_time() - c0)
        walls.append(time.perf_counter() - w0)
    return max(sorted(walls)[1], sorted(cpus)[1]) * 1000.0


def redos_bench(limit_ms=25.0):
    rows = []
    probes = _probes()
    was = gc.isenabled()
    try:
        for name, fn in probes:
            gc.enable()
            on = _time(fn)
            gc.disable()
            off = _time(fn)
            rows.append({"probe": name, "ms": round(max(on, off), 3)})
    finally:
        if was:
            gc.enable()
        else:
            gc.disable()
    worst = max(r["ms"] for r in rows)
    ok = worst <= limit_ms
    rep = {"command": "redos-bench", "schema": SCHEMA, "item": ITEM, "status": "REDOS_OK" if ok else "REDOS_HOLD",
           "probes": len(rows), "limit_ms": limit_ms, "worst_ms": worst, "rows": rows,
           "python": "%d.%d.%d" % sys.version_info[:3]}
    return rep, (0 if ok else 1)


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
