#!/usr/bin/env python3
"""PetFinder v5.6 Pages release and Writeup diff reconciliation pack (Item 776).

Academic entry luohu-arch. Offline, stdlib only: no network, no subprocess, no GPU, no ffmpeg, no Kokoro.

Commands (run from any directory; exit 0 pass, 1 a check failed with a JSON report on stdout, 2 refused with an
empty stdout and one "error:" line on stderr; there is no --help):

  verify --train-csv <abs file> [--out <abs new file>]
  simulate-matrix
  redos-bench

verify reconciles three things and prints one deterministic JSON report:
  1. media: the verified v5.2.2 Unlisted demo link and its pinned MP4 are recorded as v5.2.2 baseline media only;
     the v5.6 video stays MP4_HOLD_PENDING_KOKORO and the BM/ZH copy stays NEEDS_NATIVE_REVIEW.
  2. pages: a reproducible deployment manifest for /v56/, /v56_share_studio/ and /v56_portal/ (byte counts and
     SHA-256 read from the frozen assets) plus zero-touch locks for the live routes /, /v5/, /v51/, /v52/.
  3. writeup: the v5.6 Writeup delta (read from the frozen pack script with ast, never executed) against the
     v5.2.2 Writeup draft: word budgets, placeholders, at signs, commercial cross-links and train IDs.
"""

import ast
import gc
import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import time
import unicodedata

SCHEMA = "petfinder-v56-pages-release-reconcile/1"
ITEM = "776"
AT = chr(64)

# ----------------------------------------------------------------------------------------------- pinned facts

HOLD = "MP4_HOLD_PENDING_KOKORO"
NATIVE = "NEEDS_NATIVE_REVIEW"
V522_URL = "https://youtu.be/_jWbi9JWWdo"
V522_TAG = "v5.2.2"
V522_ITEM = "571"
V522_COMMIT12 = "35e7c9b2d41d"
V522_MP4_SHA12 = "8e29b8774057"
TRAIN_SHA12 = "589f0edc5cac"
TRAIN_IDS = 20588

# (route, source dir relative to the competition dir, ((name, bytes, sha256), ...))
DEPLOY_ROUTES = (
    ("/v56/", "web/v56", (
        ("MANIFEST.json", 823, "1dd9ac582f8ad31245c488e06501fa849bde9e20076ae6b880efe2a1981f4513"),
        ("app.css", 2030, "c7dda71f5b6bcaabcc1a69214189e1fd65bcea058ad46a3c2fd8c8e0584e3f9e"),
        ("core.js", 35530, "9c63d09140d491fa09a668a30003d5264d5ca54961c22e717877bbba013afbad"),
        ("extras.js", 5661, "e6a47b4503b60841d5f327b603c0c4eb9c4677e19fbac32c304cb7419af1d275"),
        ("index.html", 5144, "48d1a526424b292e79c33432fe1db2233f7233b100185f85ff2456d441274264"),
        ("model_v51.js", 249117, "99b4f367d64c806dbdc21c49e96dff90233eb31e942dc7f8033047aaf7c80888"),
        ("triage.js", 4966, "00760dd3a8af42a29bad2ff60c285efa47ebc930994e8d6df56394a11dc2293a"))),
    ("/v56_share_studio/", "web/v56_share_studio", (
        ("MANIFEST.json", 558, "b8631d3ac1ef23089e0dbb15148f73ebe7c89d1c8a5089601a4cdc874845f6eb"),
        ("app.css", 2164, "fdfda8fa5ab0ba11f74ac9a4ffa7e5a5a50f154ea056076be34329bc4c08a3b2"),
        ("index.html", 4512, "9dcf9db98fa8aa4311811836b5250575bd9ace52a8773b20de9e4a454b2cacf0"),
        ("share_studio.js", 33824, "6fcf6a898ac15d077f6329bb77956072ab2dc22581c06d750dae4d66960b70f5"))),
    ("/v56_portal/", "web/v56_portal", (
        ("MANIFEST.json", 425, "7740f97175bb29f595adfe36e7b4a2f4918ddf85e133eab4b19ebb273ed7d1fb"),
        ("app.css", 1069, "6cd6f291ced25176a033deaabc4ee82e1e64e4cb72e5971c90c07b9b8c39034d"),
        ("index.html", 2389, "16233d6374399242f2a0ba786b01d904814a7688ddb45d701d7f657c116591f1"))),
)

# (route, source dir, recursive, file count, tree sha256): live routes that the release must not touch.
PRESERVE_ROUTES = (
    ("/", "web", False, 9, "72eddc2b7afaa1e54cf0eab0262bff4120b9410c327e031e6cc8c42d6d6b902c"),
    ("/v5/", "web/v5", True, 11, "0de1413a7583f4949e58de00d5900e31478a5cd4bfb71c0def3d57f950e93758"),
    ("/v51/", "web/v51", True, 11, "65b4a56c51f891b262868cde1c2d35a16f1a4a4b51c5ef3519a57dc85b709c0a"),
    ("/v52/", "web/v52", True, 9, "9df8d64521e5ff03971d442dd0656d747df64c5c334dd58a162380bbf2a0f23f"),
)

PACK_SCRIPT = ("scripts/v56_writeup_submission_pack.py", 78544,
               "a60d4b2d65184ac9a9a546b123fa7a1c62cfba32c80b2410aa277b356597d7e2")
V522_WRITEUP = ("writeup/WRITEUP_V521_DRAFT.md", 9270,
                "c5b0608aeec8b99fcf49fda1d642a9da433493731d3408c625748784a11f055b")
LAUNCH_CARD = ("docs/v521_launch_card.md", 5396,
               "93194a758c44ffd2199618b65f90d23a3a9ea3cf0607f1284fd04e9c4b02bf23")
V56_DELTA_BYTES = 4594          # v56_writeup_delta.md as emitted by the Item 734 pack
V56_DELTA_SHA12 = "6c705026fcbb"
V522_PLACEHOLDERS = ("[[PENDING_V521_CODE_COMMIT]]", "[[PENDING_V521_VIDEO_URL]]")
SHARED_PINS = ("bf84f90a4bc8",)  # the model bundle is unchanged from v5.1 through v5.2.2 to v5.6
WORD_LIMIT = 1500
OWN_FILES = ("scripts/v56_pages_release_reconcile.py", "tests/test_v56_pages_release_reconcile.py",
             "docs/v56_pages_release_reconcile.md")

FILE_CAP = 512 * 1024
CSV_CAP = 8 * 1024 * 1024
SCAN_CAP = 512 * 1024           # characters per scanned view
JSON_CAP = 64 * 1024
JSON_DEPTH = 32
REDOS_MAX_MS = 20.0
TMP_PREFIX = "i776."


def _j(*parts):
    return "".join(parts)


# Commercial identity and marketplaces, stored reversed so this file (also in its letters-only view) does not
# carry them. Long distinctive names are matched on the letters-and-digits-only view (so separators cannot split
# them); the short name that also occurs inside ordinary words is matched as a whole word only.
COMMERCIAL_COMPACT = tuple(s[::-1] for s in ("tlauhoulux", "rrevif", "krowpu", "ezipcm"))
COMMERCIAL_WORD = tuple(s[::-1] for s in ("yfipa", "artnoc"))
COMMERCIAL_RAW = tuple(s[::-1] for s in ("moc.artnoc", "tla-uhoulux"))
VIDEO_MARKERS = ("youtu.be", "youtube", "vimeo", ".mp4", ".mov", ".webm", ".mkv")
AT_FORMS = (AT, "\uff20", "\ufe6b", _j("&#", "64;"), _j("&#x", "40;"), _j("%", "40"), _j("&com", "mat;"))


class Refusal(Exception):
    """Unsafe path, unsafe file, bad command line or malformed input; the CLI exits 2."""

    def __init__(self, code, msg):
        Exception.__init__(self, "%s: %s" % (code, msg))
        self.code = code


# ----------------------------------------------------------------------------------------------- safe file access

def _ctrl(s):
    return any(ord(c) < 32 or ord(c) == 127 for c in s)


def check_abs_path(path, what):
    """Absolute, normalised, no control characters, and no symlink in any existing component."""
    if type(path) is not str or not path:
        raise Refusal("BAD_PATH", "%s must be a non-empty string" % what)
    if _ctrl(path) or not path.startswith("/") or os.path.normpath(path) != path or path.startswith("//"):
        raise Refusal("BAD_PATH", "%s must be absolute and normalised" % what)
    parts = path.split("/")[1:]
    cur = ""
    for i, part in enumerate(parts):
        if part in ("", ".", ".."):
            raise Refusal("PATH_TRAVERSAL", "%s has a bad component" % what)
        cur = cur + "/" + part
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            if i == len(parts) - 1:
                return None
            raise Refusal("BAD_PATH", "%s: a parent directory is missing" % what) from None
        except OSError:
            raise Refusal("BAD_PATH", "%s cannot be inspected" % what) from None
        if stat.S_ISLNK(st.st_mode):
            raise Refusal("SYMLINK", "%s has a symlinked component" % what)
        if i < len(parts) - 1 and not stat.S_ISDIR(st.st_mode):
            raise Refusal("BAD_PATH", "%s: a parent is not a directory" % what)
    return st


def read_regular(path, cap, what):
    """Read a regular file through O_NOFOLLOW | O_NONBLOCK after an lstat, refusing FIFOs, devices and links."""
    fd = open_regular(path, cap, what)
    try:
        chunks = []
        total = 0
        while True:
            b = os.read(fd, 65536)
            if not b:
                break
            total += len(b)
            if total > cap:
                raise Refusal("OVERSIZE", "%s is over the size cap" % what)
            chunks.append(b)
    finally:
        os.close(fd)
    return b"".join(chunks)


class _HashReader(io.RawIOBase):
    """Raw reader over an open descriptor that hashes every byte and enforces a byte cap while streaming."""

    def __init__(self, fd, cap):
        io.RawIOBase.__init__(self)
        self.fd, self.cap, self.total, self.sha = fd, cap, 0, hashlib.sha256()

    def readable(self):
        return True

    def readinto(self, buf):
        b = os.read(self.fd, len(buf))
        self.total += len(b)
        if self.total > self.cap:
            raise Refusal("OVERSIZE", "input is over the size cap")
        self.sha.update(b)
        buf[:len(b)] = b
        return len(b)

    def close(self):
        if not self.closed:
            os.close(self.fd)
        io.RawIOBase.close(self)


def open_regular(path, cap, what):
    """An O_RDONLY | O_NOFOLLOW | O_NONBLOCK descriptor of a regular file (lstat first, then an inode match)."""
    try:
        st = os.lstat(path)
    except OSError:
        raise Refusal("BAD_PATH", "%s is missing" % what) from None
    if stat.S_ISLNK(st.st_mode):
        raise Refusal("SYMLINK", "%s is a symlink" % what)
    if not stat.S_ISREG(st.st_mode):
        raise Refusal("NON_REGULAR", "%s is not a regular file" % what)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        raise Refusal("BAD_PATH", "%s cannot be opened" % what) from None
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode) or (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino):
            raise Refusal("NON_REGULAR", "%s changed while opening" % what)
        if fst.st_size > cap:
            raise Refusal("OVERSIZE", "%s is over the size cap" % what)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _safe_rel(rel):
    if type(rel) is not str or not rel or _ctrl(rel) or rel.startswith("/") or "\\" in rel:
        raise Refusal("PATH_TRAVERSAL", "bad relative path")
    for part in rel.split("/"):
        if part in ("", ".", ".."):
            raise Refusal("PATH_TRAVERSAL", "bad relative path")
    return rel


def _join_checked(root, rel):
    """root + rel with every component below root lstat-checked (no symlink, directories only above the leaf)."""
    _safe_rel(rel)
    cur = root
    parts = rel.split("/")
    for part in parts[:-1]:
        cur = cur + "/" + part
        try:
            st = os.lstat(cur)
        except OSError:
            raise Refusal("BAD_PATH", "%s is missing" % rel) from None
        if stat.S_ISLNK(st.st_mode):
            raise Refusal("SYMLINK", "%s has a symlinked component" % rel)
        if not stat.S_ISDIR(st.st_mode):
            raise Refusal("NON_REGULAR", "%s has a non-directory parent" % rel)
    return cur + "/" + parts[-1]


def _list_dir(path, rel):
    try:
        st = os.lstat(path)
    except OSError:
        raise Refusal("BAD_PATH", "%s is missing" % rel) from None
    if stat.S_ISLNK(st.st_mode):
        raise Refusal("SYMLINK", "%s is a symlink" % rel)
    if not stat.S_ISDIR(st.st_mode):
        raise Refusal("NON_REGULAR", "%s is not a directory" % rel)
    try:
        names = os.listdir(path)
    except OSError:
        raise Refusal("BAD_PATH", "%s cannot be listed" % rel) from None
    if len(names) > 4096:
        raise Refusal("OVERSIZE", "%s lists too many entries" % rel)
    for n in names:
        if _ctrl(n) or not n.isascii() or n in (".", "..") or "/" in n:
            raise Refusal("PATH_TRAVERSAL", "%s holds an unsafe name" % rel)
    return sorted(names)


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


# ----------------------------------------------------------------------------------------------- linear scanners

def _need_text(text, what="text"):
    if type(text) is not str:
        raise Refusal("BAD_INPUT", "%s must be a str" % what)
    if len(text) > SCAN_CAP:
        raise Refusal("OVERSIZE", "%s is over the scan cap" % what)
    return text


def fold(text):
    """NFKC + casefold view (C-level passes), capped again after folding."""
    v = unicodedata.normalize("NFKC", _need_text(text)).casefold()
    if len(v) > SCAN_CAP:
        raise Refusal("OVERSIZE", "folded text is over the scan cap")
    return v


_ALNUM = bytes(range(48, 58)) + bytes(range(97, 123))
_DROP_NON_ALNUM = bytes(b for b in range(256) if b not in _ALNUM)
_SPACE_NON_ALNUM = bytes(b if b in _ALNUM else 32 for b in range(256))


def compact(view):
    """Lower-case ASCII letters and digits only (non-ASCII and punctuation dropped), via bytes passes."""
    return view.encode("ascii", "ignore").translate(None, _DROP_NON_ALNUM).decode("ascii")


def at_sign_hits(text):
    t = _need_text(text)
    low = t.lower()
    return sum(low.count(f) for f in AT_FORMS)


def commercial_hits(text):
    v = fold(text)
    c = compact(v)
    w = " " + v.encode("ascii", "replace").translate(_SPACE_NON_ALNUM).decode("ascii") + " "
    hits = [tok for tok in COMMERCIAL_COMPACT if tok in c]
    hits += [tok for tok in COMMERCIAL_WORD if " " + tok + " " in w]
    hits += [tok for tok in COMMERCIAL_RAW if tok in v]
    return sorted(set(hits))


def video_marker_hits(text):
    v = fold(text)
    return sorted(m for m in VIDEO_MARKERS if m in v)


def pending_count(text):
    return _need_text(text).count("[[PENDING_")


def word_count(text):
    return len(_need_text(text).split())


def text_hygiene(text):
    """(ascii, lf_only, max_col) without per-character Python loops."""
    t = _need_text(text)
    return t.isascii(), "\r" not in t, max((len(x) for x in t.split("\n")), default=0)


def build_id_table(ids):
    """Frozen ID table: (frozenset of lower-case IDs, sorted tuple of their lengths)."""
    if type(ids) not in (set, frozenset):
        raise Refusal("BAD_INPUT", "ids must be a set")
    out = set()
    for x in ids:
        if type(x) is not str or not x or not x.isascii() or not x.isalnum() or len(x) > 64:
            raise Refusal("BAD_INPUT", "every ID must be a short ASCII alphanumeric str")
        out.add(x.lower())
    lens = tuple(sorted({len(x) for x in out}))
    if len(lens) > 4:
        raise Refusal("BAD_INPUT", "too many ID lengths")
    return frozenset(out), lens


def id_hits(text, table):
    """Count of train-ID occurrences in the NFKC-casefolded text: every window of each ID length inside every
    maximal ASCII alphanumeric run is one set lookup, so the cost is linear in the text length."""
    if type(table) is not tuple or len(table) != 2 or type(table[0]) is not frozenset or type(table[1]) is not tuple:
        raise Refusal("BAD_INPUT", "table must come from build_id_table")
    idset, lens = table
    if not lens:
        return 0
    v = fold(text)
    a = v.encode("ascii", "replace")
    runs = a.translate(_SPACE_NON_ALNUM).split()
    lo = lens[0]
    n = 0
    for r in runs:
        lr = len(r)
        if lr < lo:
            continue
        s = r.decode("ascii")
        for k in lens:
            if lr < k:
                break
            if lr == k:
                n += s in idset
            else:
                n += sum(1 for i in range(lr - k + 1) if s[i:i + k] in idset)
    return n


def load_json_strict(data):
    """Strict JSON: bytes, size cap, depth pre-scan (linear), no duplicate keys, no NaN or Infinity."""
    if type(data) is not bytes:
        raise Refusal("BAD_INPUT", "json input must be bytes")
    if len(data) > JSON_CAP:
        raise Refusal("OVERSIZE", "json over cap")
    depth = 0
    stripped = data.replace(b"\\\\", b"").replace(b'\\"', b"")
    for seg_i, seg in enumerate(stripped.split(b'"')):
        if seg_i % 2:
            continue
        for ch in seg.translate(None, bytes(b for b in range(256) if b not in b"[]{}")):
            depth += 1 if ch in (91, 123) else -1
            if depth > JSON_DEPTH:
                raise Refusal("MALFORMED", "json too deep")

    def pairs(kv):
        d = {}
        for k, val in kv:
            if k in d:
                raise Refusal("MALFORMED", "duplicate json key")
            d[k] = val
        return d

    def bad_const(x):
        raise Refusal("MALFORMED", "non-finite json number")

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=bad_const)
    except Refusal:
        raise
    except (ValueError, RecursionError):
        raise Refusal("MALFORMED", "json does not parse") from None


# ----------------------------------------------------------------------------------------------- train IDs

def load_train_ids(path, pin=TRAIN_SHA12):
    """RescuerID + PetID set from train.csv (read in place, never copied); pin None only for synthetic tests."""
    import csv
    check_abs_path(path, "--train-csv")
    fd = open_regular(path, CSV_CAP, "--train-csv")
    raw = _HashReader(fd, CSV_CAP)
    text = io.TextIOWrapper(io.BufferedReader(raw, 65536), encoding="utf-8", newline="")
    ids = set()
    try:
        rows = csv.reader(text)
        head = next(rows)
        if "PetID" not in head or "RescuerID" not in head:
            raise Refusal("MALFORMED", "--train-csv: PetID/RescuerID missing")
        ip, ir = head.index("PetID"), head.index("RescuerID")
        for row in rows:
            if len(row) != len(head):
                raise Refusal("MALFORMED", "--train-csv: short row")
            ids.add(row[ip])
            ids.add(row[ir])
    except (UnicodeDecodeError, StopIteration, csv.Error):
        raise Refusal("MALFORMED", "--train-csv does not parse") from None
    finally:
        text.close()
    if pin is not None and raw.sha.hexdigest()[:12] != pin:
        raise Refusal("PIN_MISMATCH", "--train-csv is not the pinned train.csv")
    if pin is not None and len(ids) != TRAIN_IDS:
        raise Refusal("PIN_MISMATCH", "--train-csv ID count differs")
    return ids


# ----------------------------------------------------------------------------------------------- media and holds

def media_block():
    return {
        "v522_baseline": {"tag": V522_TAG, "item": V522_ITEM, "release_commit12": V522_COMMIT12,
                          "mp4_sha12": V522_MP4_SHA12, "unlisted_demo_link": V522_URL,
                          "scope": "v5.2.2 baseline media only; not a v5.6 video"},
        "v56": {"video_status": HOLD, "translation_status": NATIVE, "video_url": None,
                "kokoro_mp4_rendered": False, "kokoro_mp4_uploaded": False},
    }


def override_seal(rec):
    body = {k: rec[k] for k in sorted(rec) if k != "seal"}
    return _sha(canon(body).encode("ascii"))


OVERRIDE_KEYS = ("clears", "evidence_sha256", "item", "kind", "seal", "signer")


def check_override(rec):
    """An explicit signed override record. The seal is a SHA-256 integrity seal over the other fields, not a
    cryptographic signature: it proves the record was written as a whole, the owner still has to approve it."""
    f = []
    if type(rec) is not dict or tuple(sorted(rec)) != OVERRIDE_KEYS:
        return ["OVERRIDE_SHAPE"]
    if rec["kind"] != "hold-override" or rec["signer"] != "luohu-arch" or type(rec["item"]) is not str:
        f.append("OVERRIDE_FIELDS")
    cl = rec["clears"]
    if type(cl) is not list or not cl or any(c not in (HOLD, NATIVE) for c in cl) or len(set(cl)) != len(cl):
        f.append("OVERRIDE_CLEARS")
    ev = rec["evidence_sha256"]
    if type(ev) is not str or len(ev) != 64 or any(c not in "0123456789abcdef" for c in ev):
        f.append("OVERRIDE_EVIDENCE")
    if not f and rec["seal"] != override_seal(rec):
        f.append("OVERRIDE_SEAL")
    return f


def _strings(obj, path, out, budget):
    budget[0] -= 1
    if budget[0] < 0:
        raise Refusal("OVERSIZE", "candidate manifest too large")
    if type(obj) is dict:
        for k in sorted(obj):
            if type(k) is not str:
                raise Refusal("BAD_INPUT", "non-str key")
            out.append((path + "/" + k + "#key", k))
            _strings(obj[k], path + "/" + k, out, budget)
    elif type(obj) is list:
        for i, x in enumerate(obj):
            _strings(x, path + "/" + str(i), out, budget)
    elif type(obj) is str:
        out.append((path, obj))
    elif obj is not None and type(obj) not in (bool, int, float):
        raise Refusal("BAD_INPUT", "unsupported value type")


def check_media(cand, override=None):
    """Fail-closed hold check on a candidate release media block. Returns sorted finding codes."""
    f = set()
    if type(cand) is not dict or set(cand) != {"v522_baseline", "v56"}:
        return ["MEDIA_SHAPE"]
    base, v56 = cand["v522_baseline"], cand["v56"]
    if type(base) is not dict or type(v56) is not dict:
        return ["MEDIA_SHAPE"]
    want = media_block()
    if base != want["v522_baseline"]:
        f.add("V522_MEDIA_DRIFT")
    if set(v56) != set(want["v56"]):
        f.add("MEDIA_SHAPE")
    cleared = set()
    if v56.get("video_status") != HOLD:
        cleared.add(HOLD)
    if v56.get("translation_status") != NATIVE:
        cleared.add(NATIVE)
    if v56.get("video_url") is not None or v56.get("kokoro_mp4_rendered") is not False \
            or v56.get("kokoro_mp4_uploaded") is not False:
        cleared.add(HOLD)
    if cleared:
        if override is None:
            f.add("HOLD_CLEARED_WITHOUT_OVERRIDE")
        else:
            of = check_override(override)
            if of:
                f.update(of)
                f.add("HOLD_CLEARED_WITHOUT_OVERRIDE")
            elif not cleared <= set(override["clears"]):
                f.add("HOLD_CLEARED_WITHOUT_OVERRIDE")
    strings = []
    _strings(cand, "", strings, [10000])
    for p, s in strings:
        if p == "/v522_baseline/unlisted_demo_link" and s == V522_URL:
            continue
        if video_marker_hits(s):
            f.add("INVENTED_VIDEO_URL")
        if at_sign_hits(s) or commercial_hits(s):
            f.add("MEDIA_TEXT")
    return sorted(f)


# ----------------------------------------------------------------------------------------------- pages manifest

def _tree(root, rel, recursive, out):
    path = _join_checked(root, rel)
    for name in _list_dir(path, rel):
        sub = rel + "/" + name
        st = os.lstat(path + "/" + name)
        if stat.S_ISLNK(st.st_mode):
            raise Refusal("SYMLINK", "%s is a symlink" % sub)
        if stat.S_ISDIR(st.st_mode):
            if recursive:
                _tree(root, sub, recursive, out)
            continue
        if not stat.S_ISREG(st.st_mode):
            raise Refusal("NON_REGULAR", "%s is not a regular file" % sub)
        b = read_regular(path + "/" + name, FILE_CAP, sub)
        out.append((sub, len(b), _sha(b)))
    return out


def tree_digest(entries):
    return _sha("".join("%s\t%d\t%s\n" % e for e in entries).encode("ascii"))


def build_pages(root, routes=DEPLOY_ROUTES, preserve=PRESERVE_ROUTES, pinned=True):
    """(manifest dict, findings, blobs) for the deploy routes; refuses unsafe trees and duplicate targets."""
    seen_routes, seen_src = set(), set()
    for route, src, _files in routes:
        _safe_rel(src)
        if route in seen_routes or src.lower() in seen_src:
            raise Refusal("DUPLICATE_ROUTE", "duplicate route or source %s" % route)
        seen_routes.add(route)
        seen_src.add(src.lower())
    for route, src, _rec, _n, _pin in preserve:
        _safe_rel(src)
        if route in seen_routes or src.lower() in seen_src:
            raise Refusal("DUPLICATE_ROUTE", "deploy target overlaps preserved route %s" % route)
    findings = []
    blobs = {}
    out_routes = []
    for route, src, files in routes:
        path = _join_checked(root, src)
        names = _list_dir(path, src)
        entries = []
        for name in names:
            st = os.lstat(path + "/" + name)
            if stat.S_ISLNK(st.st_mode):
                raise Refusal("SYMLINK", "%s/%s is a symlink" % (src, name))
            if not stat.S_ISREG(st.st_mode):
                raise Refusal("NON_REGULAR", "%s/%s is not a regular file" % (src, name))
            if st.st_nlink != 1:
                raise Refusal("NON_REGULAR", "%s/%s is hard-linked" % (src, name))
            b = read_regular(path + "/" + name, FILE_CAP, src + "/" + name)
            blobs[src + "/" + name] = b
            entries.append({"name": name, "bytes": len(b), "sha256": _sha(b)})
        got = tuple((e["name"], e["bytes"], e["sha256"]) for e in entries)
        if pinned and got != tuple(files):
            findings.append("PAGES_PIN_DRIFT: " + route)
        mf = blobs.get(src + "/MANIFEST.json")
        if mf is None:
            findings.append("PAGES_MANIFEST_MISSING: " + route)
        else:
            m = load_json_strict(mf)
            listed = m.get("files") if type(m) is dict else None
            want = {e["name"]: {"bytes": e["bytes"], "sha256": e["sha256"]} for e in entries
                    if e["name"] != "MANIFEST.json"}
            if listed != want:
                findings.append("PAGES_MANIFEST_MISMATCH: " + route)
            if type(m) is dict and "video_status" in m and m.get("video_status") != HOLD:
                findings.append("PAGES_HOLD_CLEARED: " + route)
            if type(m) is dict and "translation_status" in m and m.get("translation_status") != NATIVE:
                findings.append("PAGES_NATIVE_CLEARED: " + route)
        out_routes.append({"route": route, "source": src, "files": entries,
                           "tree_sha256": tree_digest([(src + "/" + e["name"], e["bytes"], e["sha256"])
                                                       for e in entries]),
                           "action": "PUBLISH_NEW_SUBDIR"})
    locks = []
    for route, src, rec, count, pin in preserve:
        ents = _tree(root, src, rec, [])
        dig = tree_digest(ents)
        if pinned and (len(ents) != count or dig != pin):
            findings.append("PRESERVE_DRIFT: " + route)
        locks.append({"route": route, "source": src, "scope": "recursive" if rec else "top-level files",
                      "files": len(ents), "tree_sha256": dig, "mutate": False, "overwrite": False, "delete": False})
    return {"deploy": out_routes, "preserve": locks}, findings, blobs


# ----------------------------------------------------------------------------------------------- writeup diff

def extract_v56_delta(src_bytes):
    """BEGIN + WRITEUP_BODY + END + LF from the pack script source, read with ast (never executed)."""
    try:
        tree = ast.parse(src_bytes.decode("utf-8"))
    except (UnicodeDecodeError, SyntaxError, ValueError):
        raise Refusal("MALFORMED", "pack script does not parse") from None
    consts = {}
    for node in tree.body:
        if type(node) is ast.Assign and len(node.targets) == 1 and type(node.targets[0]) is ast.Name:
            name = node.targets[0].id
            v = node.value
            if name in ("BEGIN", "END") and type(v) is ast.Constant and type(v.value) is str:
                consts[name] = v.value
            elif name == "WRITEUP_BODY" and type(v) is ast.Call and type(v.func) is ast.Attribute \
                    and v.func.attr == "join" and type(v.func.value) is ast.Constant and v.func.value.value == "\n" \
                    and len(v.args) == 1 and type(v.args[0]) is ast.Tuple \
                    and all(type(e) is ast.Constant and type(e.value) is str for e in v.args[0].elts):
                consts[name] = "\n".join(e.value for e in v.args[0].elts)
    if set(consts) != {"BEGIN", "END", "WRITEUP_BODY"}:
        raise Refusal("MALFORMED", "pack script lacks the writeup constants")
    return consts["BEGIN"], consts["WRITEUP_BODY"], consts["END"]


def _uniq_words(text):
    return set(compact_words(text))


def compact_words(text):
    v = fold(text).encode("ascii", "ignore")
    return v.translate(_SPACE_NON_ALNUM).decode("ascii").split()


def writeup_contract(v56_body, v522_text, table):
    f = []
    w56, w522 = word_count(v56_body), word_count(v522_text)
    if w56 > WORD_LIMIT:
        f.append("V56_WORD_LIMIT")
    if w522 > WORD_LIMIT:
        f.append("V522_WORD_LIMIT")
    if pending_count(v56_body):
        f.append("V56_PENDING_PLACEHOLDER")
    ph = sorted({v522_text[i:v522_text.find("]]", i) + 2] for i in _find_all(v522_text, "[[PENDING_")})
    if tuple(ph) != V522_PLACEHOLDERS:
        f.append("V522_PLACEHOLDER_SET")
    for tag, t in (("V56", v56_body), ("V522", v522_text)):
        if at_sign_hits(t):
            f.append(tag + "_AT_SIGN")
        if commercial_hits(t):
            f.append(tag + "_COMMERCIAL")
        if table is not None and id_hits(t, table):
            f.append(tag + "_TRAIN_ID")
        for pin in SHARED_PINS:
            if pin not in t:
                f.append(tag + "_MISSING_SHARED_PIN")
    if video_marker_hits(v56_body):
        f.append("V56_VIDEO_LINK_WHILE_HOLD")
    if NATIVE not in v56_body:
        f.append("V56_NATIVE_LABEL_MISSING")
    a, b = _uniq_words(v56_body), _uniq_words(v522_text)
    diff = {"v56_words": w56, "v522_words": w522, "word_limit": WORD_LIMIT,
            "v56_pending": pending_count(v56_body), "v522_placeholders_repo_draft": list(ph),
            "unique_words_v56": len(a), "unique_words_v522": len(b), "unique_shared": len(a & b),
            "unique_added": len(a - b), "unique_removed": len(b - a), "shared_pins": list(SHARED_PINS)}
    return diff, f


def _find_all(text, needle):
    out = []
    i = text.find(needle)
    while i >= 0 and len(out) < 64:
        out.append(i)
        i = text.find(needle, i + 1)
    return out


# ----------------------------------------------------------------------------------------------- verify

def competition_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pinned_text(root, spec):
    rel, size, sha = spec
    b = read_regular(_join_checked(root, rel), FILE_CAP, rel)
    ok = len(b) == size and _sha(b) == sha
    try:
        return b.decode("utf-8"), ok
    except UnicodeDecodeError:
        raise Refusal("MALFORMED", "%s is not UTF-8" % rel) from None


def scan_blob(name, b, table, strict_text):
    f = []
    try:
        t = b.decode("utf-8")
    except UnicodeDecodeError:
        return ["NOT_UTF8: " + name]
    if strict_text:
        asc, lf, col = text_hygiene(t)
        if not asc or not lf or col > 120 or not t.endswith("\n"):
            f.append("OWN_HYGIENE: " + name)
    if at_sign_hits(t) and strict_text:
        f.append("AT_SIGN: " + name)
    if commercial_hits(t):
        f.append("COMMERCIAL: " + name)
    if table is not None and id_hits(t, table):
        f.append("TRAIN_ID: " + name)
    return f


def verify(root, table):
    findings = []
    pages, pf, blobs = build_pages(root)
    findings += pf
    for name in sorted(blobs):
        findings += scan_blob(name, blobs[name], table, False)
    media = media_block()
    findings += ["MEDIA: " + c for c in check_media(media)]
    card, ok = _pinned_text(root, LAUNCH_CARD)
    if not ok:
        findings.append("PIN_DRIFT: " + LAUNCH_CARD[0])
    if V522_MP4_SHA12 not in card:
        findings.append("LAUNCH_CARD_MP4_MISSING")
    if V522_URL in card:
        findings.append("LAUNCH_CARD_URL_UNEXPECTED")
    src, ok = _pinned_text(root, PACK_SCRIPT)
    if not ok:
        findings.append("PIN_DRIFT: " + PACK_SCRIPT[0])
    begin, body, end = extract_v56_delta(src.encode("utf-8"))
    delta = (begin + body + end + "\n").encode("utf-8")
    if len(delta) != V56_DELTA_BYTES or _sha(delta)[:12] != V56_DELTA_SHA12:
        findings.append("V56_DELTA_DRIFT")
    v522, ok = _pinned_text(root, V522_WRITEUP)
    if not ok:
        findings.append("PIN_DRIFT: " + V522_WRITEUP[0])
    diff, wf = writeup_contract(body, v522, table)
    findings += wf
    for rel in OWN_FILES:
        try:
            b = read_regular(_join_checked(root, rel), FILE_CAP, rel)
        except Refusal as e:
            findings.append("OWN_FILE_" + e.code + ": " + rel)
            continue
        findings += scan_blob(rel, b, table, True)
    report = {
        "schema": SCHEMA, "item": ITEM, "identity": "academic",
        "media": media, "pages": pages,
        "writeup": {"v56_delta_bytes": len(delta), "v56_delta_sha256": _sha(delta),
                    "v522_draft": V522_WRITEUP[0], "v522_draft_sha256": V522_WRITEUP[2], "diff": diff},
        "train_ids": {"csv_sha12": TRAIN_SHA12, "ids": TRAIN_IDS if table is not None else 0,
                      "hits": sum(1 for x in findings if "TRAIN_ID" in x)},
        "findings": sorted(findings),
        "status": "RELEASE_RECONCILE_GO" if not findings else "RELEASE_RECONCILE_HOLD",
    }
    report["digest"] = _sha(canon(report).encode("ascii"))
    return report


def render(report):
    return json.dumps(report, sort_keys=True, indent=1, ensure_ascii=True, allow_nan=False) + "\n"


# ----------------------------------------------------------------------------------------------- simulate-matrix

def _wr(path, data, mode="wb"):
    with open(path, mode) as fh:
        fh.write(data)


def _fixture(base):
    """A tiny synthetic competition tree with one deploy route and one preserved route."""
    os.mkdir(base + "/web")
    os.mkdir(base + "/web/site")
    os.mkdir(base + "/web/keep")
    files = {"web/site/a.txt": b"alpha\n", "web/keep/b.txt": b"beta\n", "web/root.txt": b"root\n"}
    for rel, b in files.items():
        _wr(base + "/" + rel, b)
    man = {"files": {"a.txt": {"bytes": 6, "sha256": _sha(b"alpha\n")}}}
    _wr(base + "/web/site/MANIFEST.json", canon(man).encode("ascii"))
    routes = (("/site/", "web/site", ()),)
    keep = (("/keep/", "web/keep", True, 1, ""),)
    return routes, keep


def _case(fn):
    try:
        r = fn()
        return sorted(r) if r else ["OK"]
    except Refusal as e:
        return ["REFUSED_" + e.code]


def simulate_matrix():
    rows = []
    good = media_block()

    def mut(path, val):
        m = json.loads(canon(good))
        d = m
        for k in path[:-1]:
            d = d[k]
        d[path[-1]] = val
        return m

    ov = {"kind": "hold-override", "item": "999", "clears": [HOLD], "evidence_sha256": "0" * 64,
          "signer": "luohu-arch", "seal": ""}
    ov["seal"] = override_seal(ov)
    bad_seal = dict(ov, seal="f" * 64)
    media_cases = (
        ("media_ok", good, None, ["OK"]),
        ("hold_cleared", mut(("v56", "video_status"), "MP4_READY"), None, ["HOLD_CLEARED_WITHOUT_OVERRIDE"]),
        ("native_cleared", mut(("v56", "translation_status"), "REVIEWED"), None, ["HOLD_CLEARED_WITHOUT_OVERRIDE"]),
        ("invented_v56_url", mut(("v56", "video_url"), "https://youtu.be/AAAAAAAAAAA"), None,
         ["HOLD_CLEARED_WITHOUT_OVERRIDE", "INVENTED_VIDEO_URL"]),
        ("kokoro_rendered", mut(("v56", "kokoro_mp4_rendered"), True), None, ["HOLD_CLEARED_WITHOUT_OVERRIDE"]),
        ("kokoro_uploaded", mut(("v56", "kokoro_mp4_uploaded"), True), None, ["HOLD_CLEARED_WITHOUT_OVERRIDE"]),
        ("v522_url_drift", mut(("v522_baseline", "unlisted_demo_link"), "https://youtu.be/BBBBBBBBBBB"), None,
         ["INVENTED_VIDEO_URL", "V522_MEDIA_DRIFT"]),
        ("v522_tag_v56", mut(("v522_baseline", "tag"), "v5.6"), None, ["V522_MEDIA_DRIFT"]),
        ("v522_mp4_drift", mut(("v522_baseline", "mp4_sha12"), "000000000000"), None, ["V522_MEDIA_DRIFT"]),
        ("url_in_scope_text", mut(("v522_baseline", "scope"), "see youtube"), None,
         ["INVENTED_VIDEO_URL", "V522_MEDIA_DRIFT"]),
        ("hold_cleared_signed_override", mut(("v56", "video_status"), "MP4_READY"), ov, ["OK"]),
        ("hold_cleared_bad_seal", mut(("v56", "video_status"), "MP4_READY"), bad_seal,
         ["HOLD_CLEARED_WITHOUT_OVERRIDE", "OVERRIDE_SEAL"]),
        ("native_cleared_hold_override", mut(("v56", "translation_status"), "REVIEWED"), ov,
         ["HOLD_CLEARED_WITHOUT_OVERRIDE"]),
        ("override_wrong_signer", mut(("v56", "video_status"), "MP4_READY"), dict(ov, signer="someone"),
         ["HOLD_CLEARED_WITHOUT_OVERRIDE", "OVERRIDE_FIELDS"]),
        ("override_extra_key", mut(("v56", "video_status"), "MP4_READY"), dict(ov, extra=1),
         ["HOLD_CLEARED_WITHOUT_OVERRIDE", "OVERRIDE_SHAPE"]),
        ("media_extra_key", dict(good, extra={}), None, ["MEDIA_SHAPE"]),
    )
    for name, cand, o, want in media_cases:
        got = _case(lambda: check_media(cand, o))
        rows.append({"case": name, "want": want, "got": got, "ok": got == want})

    idt = build_id_table({"zq" + "%07x" % i for i in range(64)})
    body = "Model bundle bf84f90a4bc8 stays; copy carries NEEDS_NATIVE_REVIEW.\n"
    base = "Draft [[PENDING_V521_CODE_COMMIT]] [[PENDING_V521_VIDEO_URL]] bf84f90a4bc8\n"
    wcases = (
        ("writeup_ok", body, base, []),
        ("v56_pending", body + "[[PENDING_X]]", base, ["V56_PENDING_PLACEHOLDER"]),
        ("v56_at_sign", body + "x" + AT + "y", base, ["V56_AT_SIGN"]),
        ("v56_fullwidth_at", body + "x\uff20y", base, ["V56_AT_SIGN"]),
        ("v56_commercial", body + "rrevif"[::-1], base, ["V56_COMMERCIAL"]),
        ("v56_commercial_word", body + " " + "yfipa"[::-1] + ".", base, ["V56_COMMERCIAL"]),
        ("v56_commercial_inner_word_ok", body + " gap if y ", base, []),
        ("v56_commercial_split", body + "krow-pu"[::-1], base, ["V56_COMMERCIAL"]),
        ("v56_train_id", body + "zq0000003", base, ["V56_TRAIN_ID"]),
        ("v56_train_id_upper_glued", body + "xZQ0000005y", base, ["V56_TRAIN_ID"]),
        ("v56_video_link", body + "youtu.be/x", base, ["V56_VIDEO_LINK_WHILE_HOLD"]),
        ("v56_words", body + "w " * WORD_LIMIT, base, ["V56_WORD_LIMIT"]),
        ("v56_no_native", "bf84f90a4bc8\n", base, ["V56_NATIVE_LABEL_MISSING"]),
        ("v56_no_pin", "NEEDS_NATIVE_REVIEW\n", base, ["V56_MISSING_SHARED_PIN"]),
        ("v522_new_placeholder", body, base + "[[PENDING_Z]]", ["V522_PLACEHOLDER_SET"]),
        ("v522_words", body, base + "w " * WORD_LIMIT, ["V522_WORD_LIMIT"]),
    )
    for name, b, v, want in wcases:
        got = _case(lambda: writeup_contract(b, v, idt)[1])
        rows.append({"case": name, "want": want or ["OK"], "got": got, "ok": got == (want or ["OK"])})

    tmp = tempfile.mkdtemp(prefix=TMP_PREFIX, dir="/private/tmp")
    try:
        def fs(name, setup, want, routes_fn=None):
            d = tmp + "/" + name
            os.mkdir(d)
            routes, keep = _fixture(d)
            if setup:
                setup(d)
            if routes_fn:
                routes, keep = routes_fn(routes, keep)
            got = _case(lambda: build_pages(d, routes, keep, pinned=False)[1])
            rows.append({"case": "fs_" + name, "want": want, "got": got, "ok": got == want})

        fs("ok", None, ["OK"])
        fs("symlink_file", lambda d: os.symlink(d + "/web/site/a.txt", d + "/web/site/l.txt"), ["REFUSED_SYMLINK"])
        fs("symlink_dir", lambda d: os.symlink(d + "/web/keep", d + "/web/site/sub"), ["REFUSED_SYMLINK"])
        fs("fifo", lambda d: os.mkfifo(d + "/web/site/p"), ["REFUSED_NON_REGULAR"])
        fs("subdir", lambda d: os.mkdir(d + "/web/site/sub"), ["REFUSED_NON_REGULAR"])
        fs("hardlink", lambda d: os.link(d + "/web/site/a.txt", d + "/web/site/h.txt"), ["REFUSED_NON_REGULAR"])
        fs("preserve_symlink", lambda d: os.symlink(d + "/web/root.txt", d + "/web/keep/l"), ["REFUSED_SYMLINK"])
        fs("preserve_fifo", lambda d: os.mkfifo(d + "/web/keep/p"), ["REFUSED_NON_REGULAR"])
        fs("traversal", None, ["REFUSED_PATH_TRAVERSAL"],
           lambda r, k: ((("/x/", "web/../web/site", ()),), k))
        fs("abs_source", None, ["REFUSED_PATH_TRAVERSAL"], lambda r, k: ((("/x/", "/etc", ()),), k))
        fs("duplicate_route", None, ["REFUSED_DUPLICATE_ROUTE"], lambda r, k: (r + (("/site/", "web/keep", ()),), k))
        fs("duplicate_source_case", None, ["REFUSED_DUPLICATE_ROUTE"],
           lambda r, k: (r + (("/other/", "WEB/site", ()),), k))
        fs("overlap_preserved", None, ["REFUSED_DUPLICATE_ROUTE"],
           lambda r, k: (r, k + (("/site/", "web/x", False, 0, ""),)))
        fs("manifest_mismatch", lambda d: _wr(d + "/web/site/a.txt", b"x", "ab"),
           ["PAGES_MANIFEST_MISMATCH: /site/"])
        fs("manifest_dup_key", lambda d: _wr(d + "/web/site/MANIFEST.json", b'{"files":{},"files":{}}'),
           ["REFUSED_MALFORMED"])
        fs("manifest_hold_cleared", lambda d: _wr(d + "/web/site/MANIFEST.json", 
            canon({"files": {"a.txt": {"bytes": 6, "sha256": _sha(b"alpha\n")}}, "video_status": "READY"})
            .encode("ascii")), ["PAGES_HOLD_CLEARED: /site/"])
    finally:
        _rmtree(tmp)
    ok = all(r["ok"] for r in rows)
    out = {"schema": SCHEMA, "cases": len(rows), "rows": rows, "status": "MATRIX_GO" if ok else "MATRIX_FAIL"}
    out["digest"] = _sha(canon(out).encode("ascii"))
    return out


def _rmtree(top):
    for dirpath, dirnames, filenames in os.walk(top, topdown=False):
        for n in filenames + dirnames:
            p = os.path.join(dirpath, n)
            if os.path.islink(p) or not os.path.isdir(p):
                os.unlink(p)
            else:
                os.rmdir(p)
    os.rmdir(top)


# ----------------------------------------------------------------------------------------------- redos-bench

def _probes():
    n = 65536
    idt = build_id_table({"zq" + "%07x" % i for i in range(TRAIN_IDS)} | {"zq%030x" % i for i in range(64)})
    hexrun = ("0123456789abcdef" * (n // 16 + 1))[:n]
    zqrun = ("zq0000001" * (n // 9 + 1))[:n]
    return (
        ("at_sign_flood", lambda: at_sign_hits(AT * n)),
        ("at_entity_flood", lambda: at_sign_hits("&#64" * (n // 4))),
        ("at_fullwidth_flood", lambda: at_sign_hits("\uff20" * n)),
        ("commercial_near_miss", lambda: commercial_hits("revif "[::-1] * (n // 6))),
        ("commercial_split_punct", lambda: commercial_hits("u-p-w-o-r-" * (n // 10))),
        ("commercial_fullwidth", lambda: commercial_hits("\uff41" * n)),
        ("commercial_cjk", lambda: commercial_hits("\u4e00" * n)),
        ("commercial_combining", lambda: commercial_hits("a\u0301" * (n // 2))),
        ("video_marker_flood", lambda: video_marker_hits("youtu.b" * (n // 7))),
        ("pending_flood", lambda: pending_count("[[PENDING" * (n // 9))),
        ("word_count_1char", lambda: word_count("a " * (n // 2))),
        ("hygiene_long_line", lambda: text_hygiene("a" * n)),
        ("hygiene_many_lines", lambda: text_hygiene("\n" * n)),
        ("id_hits_hex_run", lambda: id_hits(hexrun, idt)),
        ("id_hits_all_hit", lambda: id_hits(zqrun, idt)),
        ("id_hits_short_runs", lambda: id_hits("zq00000 " * (n // 8), idt)),
        ("id_hits_fullwidth", lambda: id_hits("\uff5a\uff51" * (n // 2), idt)),
        ("id_hits_nfkc_ligature_96kib", lambda: id_hits("\ufb01" * (n // 2), idt)),
        ("json_deep_refused", lambda: _case(lambda: load_json_strict(b"[" * n))),
        ("json_string_brackets", lambda: _case(lambda: load_json_strict(b'["' + b"[" * (n - 4) + b'"]'))),
        ("json_escaped_quotes", lambda: _case(lambda: load_json_strict(b'["' + b'\\"' * (n // 2 - 2) + b'"]'))),
        ("media_check_long_scope", lambda: check_media(dict(media_block(), v522_baseline=dict(
            media_block()["v522_baseline"], scope="x" * n)))),
    )


def _median3(fn):
    ts = []
    for _ in range(3):
        t0 = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t0) * 1000.0)
    return sorted(ts)[1]


def redos_bench():
    rows = []
    for name, fn in _probes():
        fn()
        was = gc.isenabled()
        try:
            gc.enable()
            on = _median3(fn)
            gc.disable()
            off = _median3(fn)
        finally:
            if was:
                gc.enable()
            else:
                gc.disable()
        worst = max(on, off)
        rows.append({"probe": name, "gc_on_ms": round(on, 3), "gc_off_ms": round(off, 3),
                     "ok": worst <= REDOS_MAX_MS})
    worst = max(max(r["gc_on_ms"], r["gc_off_ms"]) for r in rows)
    ok = all(r["ok"] for r in rows)
    return {"probes": len(rows), "limit_ms": REDOS_MAX_MS, "worst_ms": worst, "rows": rows,
            "status": "REDOS_OK" if ok else "REDOS_FAIL"}


# ----------------------------------------------------------------------------------------------- CLI

def parse_args(argv):
    if type(argv) is not list or not argv or any(type(a) is not str for a in argv):
        raise Refusal("USAGE", "missing command")
    cmd, rest = argv[0], argv[1:]
    allowed = {"verify": ("--train-csv", "--out"), "simulate-matrix": (), "redos-bench": ()}
    if cmd not in allowed:
        raise Refusal("USAGE", "unknown command")
    opts = {}
    i = 0
    while i < len(rest):
        flag = rest[i]
        if flag not in allowed[cmd]:
            raise Refusal("USAGE", "unknown flag")
        if flag in opts:
            raise Refusal("USAGE", "duplicate flag")
        if i + 1 >= len(rest) or rest[i + 1].startswith("--"):
            raise Refusal("USAGE", "flag needs a value")
        opts[flag] = rest[i + 1]
        i += 2
    if cmd == "verify" and "--train-csv" not in opts:
        raise Refusal("USAGE", "verify needs --train-csv")
    return cmd, opts


def _prepare_out(path, root):
    st = check_abs_path(path, "--out")
    if st is not None:
        raise Refusal("BAD_PATH", "--out must not exist")
    if path == root or path.startswith(root + "/"):
        raise Refusal("BAD_PATH", "--out must be outside the competition dir")
    return path


def _write_out(path, data):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o644)
    except OSError:
        raise Refusal("BAD_PATH", "--out cannot be created") from None
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def main(argv):
    try:
        cmd, opts = parse_args(argv)
        if cmd == "verify":
            root = competition_root()
            check_abs_path(root, "competition dir")
            out = _prepare_out(opts["--out"], root) if "--out" in opts else None
            st = check_abs_path(opts["--train-csv"], "--train-csv")
            if st is None:
                raise Refusal("BAD_PATH", "--train-csv is missing")
            table = build_id_table(load_train_ids(opts["--train-csv"]))
            report = verify(root, table)
            text = render(report)
            if out is not None:
                _write_out(out, text.encode("ascii"))
            rc = 0 if report["status"] == "RELEASE_RECONCILE_GO" else 1
        elif cmd == "simulate-matrix":
            report = simulate_matrix()
            text = render(report)
            rc = 0 if report["status"] == "MATRIX_GO" else 1
        else:
            report = redos_bench()
            text = render(report)
            rc = 0 if report["status"] == "REDOS_OK" else 1
    except Refusal as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    sys.stdout.write(text)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
