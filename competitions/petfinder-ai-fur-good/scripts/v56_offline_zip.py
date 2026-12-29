"""PetFinder v5.6 K3 offline shelter distribution ZIP: deterministic build, fail-closed verify, adversarial bench.

Pure academic track. Stdlib only. Never opens a socket and never starts another process. The frozen v5.6 gate
(scripts/v56_verify.py) is imported read-only and never changed: build calls its evaluate() first and refuses
unless the page is V56_GO with all 14 gates green (0 PetID/RescuerID hits, case-sensitive and case-insensitive),
web/v56/MANIFEST.json is 823 B with sha12 1dd9ac582f8a and the model_v51.js inner slice has sha12 bf84f90a4bc8.

The ZIP holds, under petfinder-v56-offline/, the 7 frozen web/v56 files byte for byte, a generated pure-ASCII
README_SHELTER.txt and a generated SHA256SUMS that seals every other entry. Entries are sorted, dated
1980-01-01 00:00:00, deflated at level 9 with mode 0644, so two builds give the same bytes. The raw ZIP must be
<= 393,216 B (Item 673 K3 cap). It is written only to an explicit absolute path outside any git work tree
(no "..", no symlink on any segment, inode-based repository check that also catches case variants on a
case-insensitive volume, O_CREAT | O_EXCL | O_NOFOLLOW, the partial file is removed on a write error).

Usage:
    python3.12 -I -B scripts/v56_offline_zip.py build --train-csv P --out /abs/path/name.zip
    python3.12 -I -B scripts/v56_offline_zip.py verify --zip /abs/path/name.zip --train-csv P
    python3.12 -I -B scripts/v56_offline_zip.py redos-bench

build and verify print one sorted ASCII JSON document and exit 0 (status V56_ZIP_BUILT / V56_ZIP_GO).
redos-bench exits 0 (V56_ZIP_BENCH_GO) when every probe is <= 25.0 ms CPU and wall (best of 5, GC off and on),
else 1. A refusal prints nothing on stdout, one line starting with REFUSED on stderr, and exits 2.
"""

import csv
import gc
import hashlib
import io
import json
import os
import re
import stat
import struct
import sys
import time
import warnings
import zipfile
import zlib

sys.dont_write_bytecode = True
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import v56_verify as W  # noqa: E402  (frozen gate, read-only)

KIT = "petfinder-v56-offline-zip"
VERSION = "1.0.0"
PREFIX = "petfinder-v56-offline/"
WEB_NAMES = tuple(W.WEB_FILES) + ("MANIFEST.json",)
README_NAME = "README_SHELTER.txt"
SUMS_NAME = "SHA256SUMS"
ENTRY_NAMES = tuple(sorted(WEB_NAMES + (README_NAME, SUMS_NAME)))
SEALED_NAMES = tuple(n for n in ENTRY_NAMES if n != SUMS_NAME)
DATE_TIME = (1980, 1, 1, 0, 0, 0)
MODE = 0o644
BUILD_CAP = 393216
RAW_CAP = 524288
UNCOMPRESSED_CAP = 1048576
TRAIN_CAP = 64 << 20
MAX_ENTRIES = 16
MAX_PATH = 1024
MAX_NAME = 128
SUMS_CAP = 4096
MANIFEST_BYTES = 823
MANIFEST_SHA12 = "1dd9ac582f8a"
MODEL_SLICE_SHA12 = "bf84f90a4bc8"
GATE_COUNT = 14
LIMIT_MS = 25.0
EOCD_SIG = b"PK\x05\x06"
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SUMS_LINE_RE = re.compile(r"([0-9a-f]{64})  ([A-Za-z0-9_.]{1,64})")


class Refuse(Exception):
    pass


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _refusals():
    W.v55()
    return (Refuse, W.Refuse, W.V.Refuse, W.M.Refuse)


# ------------------------------------------------------------------------------------------------- paths


def _bad_text(s):
    """True when s is not a str, holds a NUL or another control character, or a lone surrogate."""
    if type(s) is not str:
        return True
    if _CTRL_RE.search(s):
        return True
    try:
        s.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def check_path(p, kind):
    """The absolute path p after the hardened checks. kind "out": the parent exists, the file does not, the name
    ends with .zip. kind "in": an existing regular file. No ".." or "." segment, no empty segment, no symlink
    on any existing segment."""
    if type(p) is not str:
        raise Refuse("path is not a string")
    if not p or len(p) > MAX_PATH:
        raise Refuse("path empty or longer than %d" % MAX_PATH)
    if _bad_text(p):
        raise Refuse("path holds a NUL, control character or lone surrogate")
    if not p.startswith("/") or p.endswith("/"):
        raise Refuse("path must be absolute and name a file")
    parts = p.split("/")[1:]
    if any(x in ("", ".", "..") for x in parts):
        raise Refuse("path holds an empty, . or .. segment")
    cur = ""
    for part in parts[:-1]:
        cur += "/" + part
        try:
            st = os.lstat(cur)
        except OSError:
            raise Refuse("path parent missing")
        if stat.S_ISLNK(st.st_mode):
            raise Refuse("symlink in path")
        if not stat.S_ISDIR(st.st_mode):
            raise Refuse("path parent is not a directory")
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        st = None
    except OSError:
        raise Refuse("path not readable")
    if kind == "out":
        if st is not None:
            raise Refuse("output already exists")
        if not p.endswith(".zip"):
            raise Refuse("output name must end with .zip")
    else:
        if st is None:
            raise Refuse("input missing")
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            raise Refuse("input is not a regular file")
    return p


def _in_repo_by_inode(p):
    """True when any ancestor directory of p is the repository root or the component directory (compared by
    device and inode, so a case variant on a case-insensitive volume matches) or holds a .git entry."""
    marks = set()
    for d in (str(W.ROOT), str(W.COMP)):
        try:
            st = os.stat(d)
            marks.add((st.st_dev, st.st_ino))
        except OSError:
            pass
    parts = p.split("/")[1:-1]
    for cur in ["/"] + ["/" + "/".join(parts[:i]) for i in range(1, len(parts) + 1)]:
        try:
            st = os.lstat(cur)
        except OSError:
            return True
        if (st.st_dev, st.st_ino) in marks:
            return True
        try:
            os.lstat(cur.rstrip("/") + "/.git")
            return True
        except FileNotFoundError:
            pass
        except OSError:
            return True
    return False


def _read_input(p, cap):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(p, flags)
    except OSError:
        raise Refuse("input open failed")
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise Refuse("input is not a regular file")
        if st.st_size > cap:
            raise Refuse("input larger than %d B" % cap)
        chunks, total = [], 0
        while True:
            b = os.read(fd, 1 << 16)
            if not b:
                break
            total += len(b)
            if total > cap:
                raise Refuse("input larger than %d B" % cap)
            chunks.append(b)
    except OSError:
        raise Refuse("input read failed")
    finally:
        os.close(fd)
    return b"".join(chunks)


def load_train_ids(p):
    """Original-case PetID/RescuerID values of the CSV at p, streamed row by row (low peak memory). Same result
    and the same refusals as the frozen v55 load_train_ids_cased: empty or NUL, invalid UTF-8 or CSV, header
    only, missing or duplicate columns, no IDs; plus no symlink (O_NOFOLLOW) and a 64 MiB cap."""
    p = check_path(p, "in")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(p, flags)
    except OSError:
        raise Refuse("train csv open failed")
    ids, rows = set(), 0
    try:
        st = os.fstat(fd)
    except OSError:
        os.close(fd)
        raise Refuse("train csv stat failed")
    if not stat.S_ISREG(st.st_mode) or st.st_size > TRAIN_CAP or st.st_size == 0:
        os.close(fd)
        raise Refuse("train csv empty, not regular or over cap")
    try:
        with io.open(fd, "r", encoding="utf-8-sig", newline="", errors="strict") as fh:
            reader = csv.reader(fh)
            head = next(reader, None)
            if head is None or any("\x00" in h for h in head):
                raise Refuse("train csv empty or NUL")
            if len(set(head)) != len(head) or "PetID" not in head or "RescuerID" not in head:
                raise Refuse("train csv columns")
            ip, ir = head.index("PetID"), head.index("RescuerID")
            for r in reader:
                rows += 1
                for i in (ip, ir):
                    if i < len(r):
                        v = r[i]
                        if "\x00" in v:
                            raise Refuse("train csv empty or NUL")
                        v = v.strip()
                        if v:
                            ids.add(v)
                for x in r:
                    if "\x00" in x:
                        raise Refuse("train csv empty or NUL")
    except (UnicodeDecodeError, csv.Error):
        raise Refuse("train csv invalid")
    except OSError:
        raise Refuse("train csv read failed")
    if rows < 1:
        raise Refuse("train csv header only")
    if not ids:
        raise Refuse("train csv has no IDs")
    return ids


def _write_new(p, data):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(p, flags, MODE)
    except OSError:
        raise Refuse("output create failed")
    try:
        view = memoryview(data)
        while view:
            n = os.write(fd, view)
            view = view[n:]
        os.fsync(fd)
    except OSError:
        os.close(fd)
        try:
            os.unlink(p)
        except OSError:
            pass
        raise Refuse("output write failed (partial file removed)")
    os.close(fd)


# ----------------------------------------------------------------------------------------------- content


def frozen_web():
    """{name: bytes} of the 7 frozen web/v56 files read without following symlinks, with the two pins."""
    W.v55()
    web = {n: W.V.read_comp(W.BUNDLE_REL + "/" + n) for n in WEB_NAMES}
    check_pins(web)
    return web


def check_pins(web):
    man = web["MANIFEST.json"]
    if len(man) != MANIFEST_BYTES or not _sha(man).startswith(MANIFEST_SHA12):
        raise Refuse("MANIFEST.json pin mismatch")
    model = web["model_v51.js"]
    if not (model.startswith(W.MODEL_PREFIX) and model.endswith(W.MODEL_SUFFIX)):
        raise Refuse("model_v51.js wrapper mismatch")
    if not _sha(model[len(W.MODEL_PREFIX):-len(W.MODEL_SUFFIX)]).startswith(MODEL_SLICE_SHA12):
        raise Refuse("model_v51.js inner slice pin mismatch")


def readme_bytes(web):
    """The generated pure-ASCII README_SHELTER.txt (depends only on the frozen web bytes)."""
    lines = [
        "PetFinder v5.6 offline shelter kit (academic demo, " + KIT + " " + VERSION + ")",
        "",
        "What this is: one web page that runs fully offline in a phone or desktop browser. It needs no",
        "internet, no account, no install and no app store. Nothing you type or choose leaves the device:",
        "the page has no network code (its CSP sets connect-src 'none'), no storage and no timers.",
        "",
        "Quick start - Android phone",
        "  1. Copy this ZIP to the phone (USB cable, SD card or Bluetooth; no internet needed).",
        "  2. Open the Files app, tap the ZIP and choose Extract.",
        "  3. Open the folder petfinder-v56-offline and tap index.html; pick a browser (Chrome or Firefox).",
        "     Some file managers cannot open local web pages; then open the browser and type the file path.",
        "Quick start - desktop or laptop (Windows, macOS, Linux)",
        "  1. Unzip (right click, Extract All / double click).",
        "  2. Double click petfinder-v56-offline/index.html; it opens in the default browser.",
        "",
        "Three steps from triage to poster",
        "  0. Tap Open triage. The list shows 12 synthetic listings SIM-0001..SIM-0012 [simulated].",
        "  1. Tap Make poster on a listing. Name, shelter and badge are prefilled.",
        "  2. Choose a photo (a placeholder is drawn if none is chosen).",
        "  3. Tap Download poster (PNG). The poster is saved on the device only.",
        "",
        "Honesty labels",
        "  NEEDS_NATIVE_REVIEW: Bahasa Malaysia and Chinese text has not been checked by a native speaker.",
        "  UNMEASURED_PENDING_PILOT: real shelter use (time saved, copy acceptance) has not been measured.",
        "  NOT_YET_RUN: opening this ZIP from local files on a real 360 px phone has not been tested yet.",
        "  [simulated]: money figures, triage bands and listings are synthetic demo data.",
        "  The page shows 0 of the 20,588 PetFinder training IDs; no real listing is included.",
        "",
        "Files (bytes, first 12 hex digits of SHA-256; full hashes in SHA256SUMS)",
    ]
    for n in WEB_NAMES:
        lines.append("  %-14s %7d  %s" % (n, len(web[n]), _sha(web[n])[:12]))
    lines += [
        "",
        "Check the files (optional, on a computer): sha256sum -c SHA256SUMS inside this folder.",
        "",
    ]
    return "\n".join(lines).encode("ascii")


def sums_bytes(files):
    return "".join("%s  %s\n" % (_sha(files[n]), n) for n in sorted(files) if n != SUMS_NAME).encode("ascii")


def kit_files(web):
    files = {n: web[n] for n in WEB_NAMES}
    files[README_NAME] = readme_bytes(web)
    files[SUMS_NAME] = sums_bytes(files)
    return files


def make_zip(files):
    """Deterministic ZIP bytes of {name: bytes} under PREFIX (sorted, fixed date, deflate 9, mode 0644)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for n in sorted(files):
            zi = zipfile.ZipInfo(PREFIX + n, date_time=DATE_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3
            zi.external_attr = MODE << 16
            zf.writestr(zi, files[n], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


# ------------------------------------------------------------------------------------------------ verify


def id_sets(cased):
    lower = {i.lower() for i in cased}
    return lower, sorted({len(i) for i in cased})


def id_hits(text, cased, lower, lengths):
    """(case-insensitive, case-sensitive) training-ID hits of text, using the frozen scanners."""
    return W.M.id_hits(text, lower, lengths), W.V.cased_id_hits(text, cased, lengths)


def parse_sums(b):
    """{name: sha256} of a SHA256SUMS body; strict format, sorted, no duplicate."""
    if len(b) > SUMS_CAP:
        raise Refuse("SHA256SUMS larger than %d B" % SUMS_CAP)
    return parse_sums_body(b)


def parse_sums_body(b):
    """parse_sums without the size cap (linear in the body; used by the bench on a 64 KiB body)."""
    try:
        text = b.decode("ascii")
    except UnicodeDecodeError:
        raise Refuse("SHA256SUMS not ASCII")
    if not text.endswith("\n") or "\r" in text:
        raise Refuse("SHA256SUMS line endings")
    out, names = {}, []
    for line in text[:-1].split("\n"):
        m = _SUMS_LINE_RE.fullmatch(line)
        if m is None:
            raise Refuse("SHA256SUMS malformed line")
        if m.group(2) in out:
            raise Refuse("SHA256SUMS duplicate name")
        out[m.group(2)] = m.group(1)
        names.append(m.group(2))
    if names != sorted(names):
        raise Refuse("SHA256SUMS not sorted")
    return out


def _check_eocd(data):
    if len(data) < 22:
        raise Refuse("zip too small")
    sig, disk, cd_disk, n_disk, n_total, cd_size, cd_off, clen = struct.unpack("<4sHHHHIIH", data[-22:])
    if sig != EOCD_SIG or clen != 0:
        raise Refuse("zip end record missing or carries a comment")
    if disk != 0 or cd_disk != 0 or n_disk != n_total:
        raise Refuse("zip spans disks")
    if n_total > MAX_ENTRIES:
        raise Refuse("zip holds more than %d entries" % MAX_ENTRIES)
    if cd_off + cd_size != len(data) - 22:
        raise Refuse("zip central directory not adjacent to end record")
    return n_total


def _check_name(name, seen):
    if type(name) is not str or not name or len(name) > MAX_NAME:
        raise Refuse("entry name empty or too long")
    if _bad_text(name):
        raise Refuse("entry name holds a NUL, control character or lone surrogate")
    if "\\" in name:
        raise Refuse("entry name holds a backslash")
    if name.startswith("/"):
        raise Refuse("entry name is absolute")
    segs = name.split("/")
    if any(s in ("", ".", "..") for s in segs):
        raise Refuse("entry name holds an empty, . or .. segment")
    if not name.startswith(PREFIX) or len(segs) != 2:
        raise Refuse("entry outside " + PREFIX)
    if name in seen or name.lower() in seen:
        raise Refuse("duplicate entry name")
    seen.add(name)
    seen.add(name.lower())
    return segs[1]


def inspect_zip(data, web, cased, lower=None, lengths=None):
    """Summary dict of a kit ZIP, or Refuse. Order: size, end record, names and modes, declared sizes, the
    entry set, bounded reads (CRC checked), SHA256SUMS, frozen web bytes, training IDs, README."""
    if type(data) is not bytes:
        raise Refuse("zip is not bytes")
    if len(data) > RAW_CAP:
        raise Refuse("zip larger than %d B" % RAW_CAP)
    n_total = _check_eocd(data)
    if lower is None or lengths is None:
        lower, lengths = id_sets(cased)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            zf = zipfile.ZipFile(io.BytesIO(data))
        with zf:
            infos = zf.infolist()
            if len(infos) != n_total:
                raise Refuse("zip entry count mismatch")
            seen, by, declared = set(), {}, 0
            for info in infos:
                rel = _check_name(info.orig_filename, seen)
                if info.flag_bits & 0x1 or info.flag_bits & 0x800:
                    raise Refuse("entry encrypted or non-ASCII flagged")
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise Refuse("entry compression method")
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise Refuse("symlink entry")
                if stat.S_IFMT(mode) not in (0, stat.S_IFREG) or stat.S_IMODE(mode) != MODE or \
                        info.external_attr & 0xFFFF or info.create_system != 3:
                    raise Refuse("entry is not a plain 0644 file")
                if info.file_size > UNCOMPRESSED_CAP:
                    raise Refuse("entry uncompressed size over cap (zip bomb)")
                declared += info.file_size
                if declared > UNCOMPRESSED_CAP:
                    raise Refuse("total uncompressed size over cap (zip bomb)")
                by[rel] = info
            extra = sorted(set(by) - set(ENTRY_NAMES))
            missing = sorted(set(ENTRY_NAMES) - set(by))
            if extra:
                raise Refuse("extra entry")
            if missing:
                raise Refuse("missing entry")
            files = {}
            for rel in ENTRY_NAMES:
                info = by[rel]
                with zf.open(info) as fh:
                    b = fh.read(info.file_size + 1)
                if len(b) != info.file_size:
                    raise Refuse("entry size mismatch")
                files[rel] = b
    except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, EOFError, zlib.error, struct.error,
            ValueError, RuntimeError, OSError, UserWarning):
        raise Refuse("zip unreadable or corrupt")
    sums = parse_sums(files[SUMS_NAME])
    if sorted(sums) != list(SEALED_NAMES):
        raise Refuse("SHA256SUMS names mismatch")
    for rel in SEALED_NAMES:
        if _sha(files[rel]) != sums[rel]:
            raise Refuse("hash mismatch vs SHA256SUMS")
    for n in WEB_NAMES:
        if files[n] != web[n]:
            raise Refuse("entry differs from frozen web/v56")
    ci = cs = 0
    for rel in ENTRY_NAMES:
        try:
            text = files[rel].decode("utf-8")
        except UnicodeDecodeError:
            raise Refuse("entry not UTF-8")
        a, b = id_hits(text, cased, lower, lengths)
        ci, cs = ci + a, cs + b
    if ci or cs:
        raise Refuse("training ID leak")
    if files[README_NAME] != readme_bytes(web):
        raise Refuse("README_SHELTER.txt differs from the generated text")
    unc = sum(len(b) for b in files.values())
    return {"entries": len(files), "raw_bytes": len(data), "uncompressed_bytes": unc, "sha256": _sha(data),
            "train_ids_checked": len(cased), "train_id_hits_case_insensitive": ci,
            "train_id_hits_case_sensitive": cs,
            "transfer_seconds": {"64kbit_s": round(len(data) * 8 / 64000.0, 2),
                                 "256kbit_s": round(len(data) * 8 / 256000.0, 2)},
            "names": [PREFIX + n for n in ENTRY_NAMES]}


# -------------------------------------------------------------------------------------------- commands


def gate(train_csv):
    """(web, cased, gate summary) after the frozen v5.6 evaluate() is V56_GO 14/14 with 0 ID hits."""
    W.v55()
    cased = load_train_ids(train_csv)
    new = W.read_new()
    _, base, base_ok = W.read_base()
    if not base_ok:
        raise Refuse("frozen base files unreadable")
    ok, doc = W.evaluate(new, base, cased)
    gates = doc.get("gates", {})
    green = sum(1 for v in gates.values() if v is True)
    if not ok or doc.get("status") != "V56_GO" or len(gates) != GATE_COUNT or green != GATE_COUNT:
        raise Refuse("frozen v5.6 gate is not V56_GO 14/14")
    if doc.get("train_id_hits_case_insensitive") != 0 or doc.get("train_id_hits_case_sensitive") != 0:
        raise Refuse("frozen v5.6 gate reports training IDs")
    web = {n: new[W.BUNDLE_REL + "/" + n] for n in WEB_NAMES}
    check_pins(web)
    summary = {"status": doc["status"], "gates_green": green, "gates_total": len(gates),
               "train_ids_checked": doc.get("train_ids_checked")}
    return web, cased, summary


def cmd_build(train_csv, out):
    out = check_path(out, "out")
    if _in_repo_by_inode(out):
        raise Refuse("output inside a git work tree")
    check_path(train_csv, "in")
    web, cased, g = gate(train_csv)
    data = make_zip(kit_files(web))
    if len(data) > BUILD_CAP:
        raise Refuse("zip larger than the %d B K3 cap" % BUILD_CAP)
    summary = inspect_zip(data, web, cased)
    _write_new(out, data)
    summary.update({"status": "V56_ZIP_BUILT", "kit": KIT, "version": VERSION, "build_cap": BUILD_CAP,
                    "v56_gate": g})
    return summary


def cmd_verify(zip_path, train_csv):
    zip_path = check_path(zip_path, "in")
    check_path(train_csv, "in")
    data = _read_input(zip_path, RAW_CAP)
    W.v55()
    cased = load_train_ids(train_csv)
    summary = inspect_zip(data, frozen_web(), cased)
    summary.update({"status": "V56_ZIP_GO", "kit": KIT, "version": VERSION})
    return summary


# ------------------------------------------------------------------------------------------------- bench


def _fill(n, seed=b"i697"):
    out, h, total = [], seed, 0
    while total < n:
        h = hashlib.sha256(h).digest()
        out.append(h)
        total += 32
    return b"".join(out)[:n]


def _raw_zip(entries, mode=MODE, create_system=3):
    """ZIP bytes of [(name, bytes)] in order (duplicates allowed), stored as given. Test and bench fixture."""
    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for name, b in entries:
                zi = zipfile.ZipInfo(name, date_time=DATE_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.create_system = create_system
                zi.external_attr = mode << 16
                zf.writestr(zi, b, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


def synthetic_ids():
    """20,588 synthetic IDs ('qz' prefix, never hex): 15,000 PetID-like and 5,588 RescuerID-like."""
    return {"qz%07d" % i for i in range(15000)} | {"qzR%029d" % i for i in range(5588)}


def bench_cases(web=None):
    """name -> (function, argument, input bytes). Every probe input is 64-256 KiB."""
    web = frozen_web() if web is None else web
    cased = synthetic_ids()
    lower, lengths = id_sets(cased)
    files = kit_files(web)
    pad = _fill(96 * 1024)

    def ins(data):
        try:
            inspect_zip(data, web, cased, lower, lengths)
        except Refuse as exc:
            return str(exc)
        return "accepted"

    def path_in(p):
        try:
            check_path(p, "in")
        except Refuse as exc:
            return str(exc)
        return "accepted"

    def kit_with(change=None, drop=None, add=None):
        f = dict(files)
        if change:
            f.update(change)
        if drop:
            f.pop(drop)
        out = [(PREFIX + n, f[n]) for n in sorted(f)]
        if add:
            out += add
        return _raw_zip(out)

    tampered = bytearray(files["model_v51.js"])
    tampered[100000] ^= 1
    bomb = dict(files)
    bomb["model_v51.js"] = b"\x00" * (8 << 20)
    cases = {
        "path_long_256k": (path_in, "/" + "a" * (256 * 1024 - 1)),
        "bad_text_surrogate_256k": (_bad_text, "a" * (256 * 1024 - 3) + "\udc00"),
        "bad_text_nul_256k": (_bad_text, "a" * (256 * 1024 - 1) + "\x00"),
        "eocd_flood_256k": (ins, EOCD_SIG * (64 * 1024)),
        "zip_bomb_8mib_declared": (ins, kit_with(change={"model_v51.js": bomb["model_v51.js"]},
                                                    add=[(PREFIX + "zz_pad.bin", pad)])),
        "too_many_entries": (ins, _raw_zip([(PREFIX + "f%02d.txt" % i, _fill(4096, b"%d" % i)) for i in range(17)])),
        "duplicate_entries": (ins, _raw_zip([(PREFIX + "index.html", pad), (PREFIX + "index.html", pad)])),
        "duplicate_case_variant": (ins, _raw_zip([(PREFIX + "index.html", pad), (PREFIX + "INDEX.html", pad)])),
        "traversal_names": (ins, _raw_zip([(PREFIX + "../evil.txt", pad)])),
        "backslash_names": (ins, _raw_zip([(PREFIX + "a\\..\\evil.txt", pad)])),
        "absolute_names": (ins, _raw_zip([("/" + PREFIX + "evil.txt", pad)])),
        "long_name_entry": (ins, _raw_zip([(PREFIX + "a" * 60000, pad)])),
        "symlink_entry": (ins, _raw_zip([(PREFIX + "index.html", pad)], mode=stat.S_IFLNK | 0o777)),
        "huge_sha256sums": (ins, kit_with(change={SUMS_NAME: b"0" * (200 * 1024)})),
        "tampered_byte": (ins, kit_with(change={"model_v51.js": bytes(tampered)})),
        "extra_file": (ins, kit_with(add=[(PREFIX + "extra.txt", pad)])),
        "missing_file": (ins, kit_with(drop="triage.js")),
        "sums_parser_64k": (lambda b: _try(parse_sums_body, b), (("0" * 64 + "  a\n") * 1000).encode("ascii")),
        "id_scan_prefix_flood_64k": (lambda s: id_hits(s, cased, lower, lengths), "qz0" * (64 * 1024 // 3 + 1)),
        "id_scan_alnum_run_64k": (lambda s: id_hits(s, cased, lower, lengths),
                                  ("qzR" + "0" * 28 + "z") * (64 * 1024 // 32)),
    }
    out = {}
    for k, (fn, arg) in cases.items():
        size = len(arg.encode("utf-8", "surrogatepass")) if isinstance(arg, str) else len(arg)
        out[k] = (fn, arg, size)
    return out


def _try(fn, arg):
    try:
        fn(arg if isinstance(arg, bytes) else arg.encode("ascii"))
    except Refuse as exc:
        return str(exc)
    return "accepted"


def _time(fn, arg):
    best_cpu = best_wall = None
    for _ in range(5):
        c0, w0 = time.process_time(), time.perf_counter()
        fn(arg)
        c1, w1 = time.process_time(), time.perf_counter()
        c, w = (c1 - c0) * 1000.0, (w1 - w0) * 1000.0
        best_cpu = c if best_cpu is None else min(best_cpu, c)
        best_wall = w if best_wall is None else min(best_wall, w)
    return best_cpu, best_wall


def run_bench(web=None):
    cases = bench_cases(web)
    rows, ok = {}, True
    was = gc.isenabled()
    try:
        for name in sorted(cases):
            fn, arg, size = cases[name]
            worst_cpu = worst_wall = 0.0
            for gc_on in (False, True):
                if gc_on:
                    gc.enable()
                else:
                    gc.disable()
                c, w = _time(fn, arg)
                worst_cpu, worst_wall = max(worst_cpu, c), max(worst_wall, w)
            passed = worst_cpu <= LIMIT_MS and worst_wall <= LIMIT_MS
            ok = ok and passed and 64 * 1024 <= size <= 256 * 1024
            rows[name] = {"input_bytes": size, "cpu_ms": round(worst_cpu, 3), "wall_ms": round(worst_wall, 3),
                          "result": str(fn(arg))[:60], "pass": passed}
    finally:
        if was:
            gc.enable()
        else:
            gc.disable()
    doc = {"status": "V56_ZIP_BENCH_GO" if ok else "V56_ZIP_BENCH_NO_GO", "kit": KIT, "version": VERSION,
           "limit_ms": LIMIT_MS, "probes": len(rows), "cases": rows,
           "max_cpu_ms": max(r["cpu_ms"] for r in rows.values()),
           "max_wall_ms": max(r["wall_ms"] for r in rows.values())}
    return ok, doc


# -------------------------------------------------------------------------------------------------- main


def refuse(msg):
    text = str(msg).encode("ascii", "backslashreplace").decode("ascii")
    text = " ".join(text.split())[:300]
    sys.stderr.write("REFUSED: %s\n" % text)
    return 2


def _pairs(args, keys):
    if len(args) != 2 * len(keys):
        raise Refuse("usage")
    got = {}
    for i in range(0, len(args), 2):
        k, v = args[i], args[i + 1]
        if k not in keys or k in got:
            raise Refuse("usage")
        got[k] = v
    return got


USAGE = ("usage: v56_offline_zip.py build --train-csv P --out Z | verify --zip Z --train-csv P | redos-bench")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        refusals = _refusals()
    except Exception as exc:  # the frozen gate could not load
        return refuse("frozen gate: %s" % type(exc).__name__)
    try:
        if any(type(a) is not str for a in argv):
            raise Refuse("usage")
        if argv[:1] == ["build"]:
            got = _pairs(argv[1:], ("--train-csv", "--out"))
            ok, out = True, cmd_build(got["--train-csv"], got["--out"])
        elif argv[:1] == ["verify"]:
            got = _pairs(argv[1:], ("--zip", "--train-csv"))
            ok, out = True, cmd_verify(got["--zip"], got["--train-csv"])
        elif argv == ["redos-bench"]:
            ok, out = run_bench()
        else:
            raise Refuse("usage")
    except refusals as exc:
        return refuse(USAGE if str(exc) == "usage" else exc)
    except (OSError, ValueError, UnicodeError, MemoryError, RecursionError) as exc:
        return refuse(type(exc).__name__)
    sys.stdout.write(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
