"""Shared Gate-3 file and JSON guards for the v5.2 launch preflight and the v5.3 card tools (stdlib only).

Nothing here opens a network connection, spawns a process or writes outside an explicitly named new file.

* ``check_text``   refuses ``str`` values holding a Unicode Cc, Cf, Cs, Co, Cn, Zl or Zp character.
* ``check_path``   refuses bytes, NUL, those categories, any ``..`` component and any symlinked parent
                   directory, except exactly the 8 OS root aliases (``/tmp``, ``/var``, ``/etc`` ->
                   ``/private/...``; ``/bin``, ``/sbin``, ``/lib``, ``/lib32``, ``/lib64`` -> ``/usr/...``),
                   which must resolve to that canonical target.
* ``read_bytes``   ``lstat`` must be a regular file (a symlinked leaf is refused), then
                   ``open(O_RDONLY|O_NOFOLLOW|O_NONBLOCK)`` and an ``fstat`` check of ``(st_dev, st_ino)``
                   against the ``lstat`` result (TOCTOU), with a size cap.
* ``write_new_file`` writes to a ``O_CREAT|O_EXCL|O_NOFOLLOW`` temp file next to the target and renames it into
                   place only if the target does not exist; the temp file is removed on any failure.
* ``loads_strict`` strict JSON: duplicate keys, ``NaN``/``Infinity``, integers over 4,300 digits, exponents
                   over 308 and nesting deeper than 64 (one explicit linear pre-scan, the same on every Python)
                   are refused, and every key and string goes through ``check_text``.
* ``walk_exact``   lists a directory tree with ``os.walk(followlinks=False)`` and refuses symlinks, special files,
                   empty directories, ``__pycache__`` and ``.pyc``/``.pyo`` files.

Every failure raises ``Unsafe`` (a ``ValueError``); callers turn it into exit code 2.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
import unicodedata

MAX_INT_DIGITS = 4300
MAX_EXP = 308
MAX_DEPTH = 64
MAX_FILE_BYTES = 64 * 1024 * 1024
FORBIDDEN_CATEGORIES = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))

#: Exactly these 8 root-level symlinks may appear in a parent chain, and only with this target.
OS_ROOT_ALIASES = {"/tmp": "/private/tmp", "/var": "/private/var", "/etc": "/private/etc",
                   "/bin": "/usr/bin", "/sbin": "/usr/sbin", "/lib": "/usr/lib",
                   "/lib32": "/usr/lib32", "/lib64": "/usr/lib64"}

_STRUCT_RE = re.compile(r'[\[\]{}"]')
HEX64_RE = re.compile(r"\A[0-9a-f]{64}\Z")
_SUMS_LINE_RE = re.compile(r"\A([0-9a-f]{64})  ([^\n]{1,1024})\Z")


class Unsafe(ValueError):
    """Unsafe or malformed input; the CLIs map it to exit code 2."""


# ------------------------------------------------------------------------------------------------ text, paths

def check_text(value, what="value", allow=frozenset()):
    """Refuse forbidden Unicode categories; ``allow`` may exempt specific characters (e.g. newline, tab)."""
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise Unsafe("%s: bytes refused" % what)
    if not isinstance(value, str):
        raise Unsafe("%s: must be a string" % what)
    if value.isprintable():
        # str.isprintable() is False for every Cc, Cf, Cs, Co, Cn, Zl and Zp character (and for Zs other than
        # U+0020), so a printable string needs no per-character lookup.
        return value
    for ch in value:
        if ch in allow:
            continue
        if unicodedata.category(ch) in FORBIDDEN_CATEGORIES:
            raise Unsafe("%s: control, format, surrogate, private-use, unassigned or separator character "
                         "U+%04X refused" % (what, ord(ch)))
    return value


def check_path(path, what="path"):
    """Validate a path string and return its absolute form; the leaf itself is not inspected here."""
    check_text(path, what)
    if path == "":
        raise Unsafe("%s: empty" % what)
    if "\x00" in path:
        raise Unsafe("%s: NUL refused" % what)
    if ".." in path.replace("\\", "/").split("/"):
        raise Unsafe("%s: '..' component refused" % what)
    absolute = os.path.abspath(path)
    parts = absolute.split(os.sep)
    cur = ""
    for part in parts[1:-1]:
        cur = cur + os.sep + part
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            raise Unsafe("%s: parent directory missing: %s" % (what, cur)) from None
        if stat.S_ISLNK(st.st_mode):
            target = OS_ROOT_ALIASES.get(cur)
            if target is None or os.path.realpath(cur) != target:
                raise Unsafe("%s: symlinked parent directory refused: %s" % (what, cur))
        elif not stat.S_ISDIR(st.st_mode):
            raise Unsafe("%s: parent is not a directory: %s" % (what, cur))
    return absolute


def check_dir(path, what="directory"):
    """A directory given on the command line: a symlink is accepted only if it is one of the 8 OS roots."""
    absolute = check_path(path, what)
    try:
        st = os.lstat(absolute)
    except FileNotFoundError:
        raise Unsafe("%s: missing" % what) from None
    if stat.S_ISLNK(st.st_mode):
        target = OS_ROOT_ALIASES.get(absolute)
        if target is None or os.path.realpath(absolute) != target:
            raise Unsafe("%s: symlink refused" % what)
        absolute = target
        st = os.lstat(absolute)
    if not stat.S_ISDIR(st.st_mode):
        raise Unsafe("%s: not a directory" % what)
    return absolute


def read_bytes(path, max_bytes=MAX_FILE_BYTES, what="file"):
    absolute = check_path(path, what)
    try:
        st = os.lstat(absolute)
    except FileNotFoundError:
        raise Unsafe("%s: missing" % what) from None
    if stat.S_ISLNK(st.st_mode):
        raise Unsafe("%s: symlink refused" % what)
    if not stat.S_ISREG(st.st_mode):
        raise Unsafe("%s: not a regular file" % what)
    if st.st_size > max_bytes:
        raise Unsafe("%s: larger than %d bytes" % (what, max_bytes))
    fd = os.open(absolute, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode) or (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino):
            raise Unsafe("%s: changed between check and open" % what)
        chunks, total = [], 0
        while total <= max_bytes:
            chunk = os.read(fd, min(1 << 20, max_bytes + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    finally:
        os.close(fd)
    if total > max_bytes:
        raise Unsafe("%s: larger than %d bytes" % (what, max_bytes))
    return b"".join(chunks)


def sha256_file(path, max_bytes=MAX_FILE_BYTES, what="file"):
    data = read_bytes(path, max_bytes, what)
    return hashlib.sha256(data).hexdigest(), len(data)


def read_text(path, max_bytes=MAX_FILE_BYTES, what="file"):
    data = read_bytes(path, max_bytes, what)
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as e:
        raise Unsafe("%s: not valid UTF-8 at byte %d" % (what, e.start)) from None


def canonical_output(path, what="output"):
    """Item 464 I-4: the real destination of an output path: realpath of its (checked) parent + basename.

    ``/tmp/x`` and ``/private/tmp/x`` give the same answer, so two outputs can be compared before any write.
    Item 476 N-1: a path in directory syntax (ending in a separator or a "." component) is refused, because
    ``os.path.abspath`` would silently drop the separator and create a regular file.
    """
    check_text(path, what)
    if path.replace("\\", "/").rsplit("/", 1)[-1] in ("", ".", ".."):
        raise Unsafe("%s: directory syntax refused (outputs are files)" % what)
    absolute = check_path(path, what)
    parent, name = os.path.split(absolute)
    if name in ("", ".", ".."):
        raise Unsafe("%s: not a file name" % what)
    return os.path.join(os.path.realpath(parent), name)


def write_new_file(path, data, what="output"):
    """Atomically create ``path`` (never overwriting or following anything) with ``data`` (bytes or str)."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    absolute = check_path(path, what)
    if os.path.lexists(absolute):
        raise Unsafe("%s: already exists (outputs are never overwritten)" % what)
    tmp = "%s.tmp-%d" % (absolute, os.getpid())
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(tmp, flags, 0o644)
    try:
        try:
            view = memoryview(data)
            while view:
                n = os.write(fd, view)
                view = view[n:]
        finally:
            os.close(fd)
        if os.path.lexists(absolute):
            raise Unsafe("%s: appeared while writing" % what)
        os.rename(tmp, absolute)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return len(data)


# ------------------------------------------------------------------------------------------------ strict JSON

def depth_ok(text, max_depth=MAX_DEPTH):
    """Raise Unsafe if arrays/objects nest deeper than ``max_depth``: one linear pass that skips strings."""
    depth, pos, n = 0, 0, len(text)
    while pos < n:
        m = _STRUCT_RE.search(text, pos)
        if m is None:
            return
        ch = m.group(0)
        if ch == '"':
            # Skip the string literal: jump from quote to quote with str.find and count the backslashes just
            # before each one (each backslash run is counted once, for the quote after it), so the scan stays
            # linear; an unterminated string ends the scan (json.loads then rejects it).
            pos = m.end()
            while True:
                q = text.find('"', pos)
                if q < 0:
                    return
                b = q
                while b > pos and text[b - 1] == "\\":
                    b -= 1
                pos = q + 1
                if (q - b) % 2 == 0:
                    break
            continue
        if ch in "[{":
            depth += 1
            if depth > max_depth:
                raise Unsafe("JSON nesting deeper than %d" % max_depth)
        elif depth:
            depth -= 1
        pos = m.end()


def _parse_int(s):
    digits = s[1:] if s[:1] == "-" else s
    if len(digits) > MAX_INT_DIGITS:
        raise Unsafe("JSON integer longer than %d digits" % MAX_INT_DIGITS)
    return int(s)


def _parse_float(s):
    if len(s) > MAX_INT_DIGITS + 32:
        raise Unsafe("JSON number too long")
    low = s.lower()
    if "e" in low:
        exp = low.split("e", 1)[1].lstrip("+-").lstrip("0")
        if len(exp) > 3 or (exp and int(exp) > MAX_EXP):
            raise Unsafe("JSON exponent beyond %d" % MAX_EXP)
    v = float(s)
    if not math.isfinite(v):
        raise Unsafe("non-finite JSON number")
    return v


def _parse_constant(name):
    raise Unsafe("JSON constant %s refused" % name)


def _pairs(pairs):
    out = {}
    for k, v in pairs:
        check_text(k, "JSON key")
        if k in out:
            raise Unsafe("duplicate JSON key %r" % k)
        out[k] = v
    return out


def _check_strings(obj, allow):
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, str):
            check_text(cur, "JSON string", allow)
        elif isinstance(cur, list):
            stack.extend(cur)
        elif isinstance(cur, dict):
            stack.extend(cur.values())


#: Notebook sources legitimately hold newlines and tabs inside string values (never inside keys).
TEXT_WHITESPACE = frozenset("\n\t\r")


def loads_strict(text, allow_text_whitespace=False):
    """Strict JSON parse. Keys never allow Cc/Cf/...; string values may allow \\n, \\t, \\r when asked."""
    if not isinstance(text, str):
        raise Unsafe("JSON input must be str")
    if text.startswith("\ufeff"):
        text = text[1:]
    depth_ok(text)
    try:
        obj = json.loads(text, parse_int=_parse_int, parse_float=_parse_float,
                         parse_constant=_parse_constant, object_pairs_hook=_pairs)
    except (json.JSONDecodeError, RecursionError) as e:
        raise Unsafe("invalid JSON: %s" % type(e).__name__) from None
    _check_strings(obj, TEXT_WHITESPACE if allow_text_whitespace else frozenset())
    return obj


def is_number(v):
    """A JSON number that is not a bool."""
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


# ------------------------------------------------------------------------------------------- exact tree walk

def walk_exact(root, what="tree"):
    """Return sorted '/'-joined relative paths of every regular file under ``root``.

    Refuses symlinks (file or directory), FIFOs and other special files, empty directories, ``__pycache__``
    directories and ``.pyc``/``.pyo`` files.
    """
    base = check_dir(root, what)
    files = []
    errors = []

    def onerror(e):
        errors.append(e)

    for cur, dirs, names in os.walk(base, followlinks=False, onerror=onerror):
        rel_dir = os.path.relpath(cur, base)
        for d in dirs:
            p = os.path.join(cur, d)
            if d == "__pycache__":
                raise Unsafe("%s: __pycache__ refused: %s" % (what, os.path.join(rel_dir, d)))
            if stat.S_ISLNK(os.lstat(p).st_mode):
                raise Unsafe("%s: symlinked directory refused: %s" % (what, os.path.join(rel_dir, d)))
        if not dirs and not names and cur != base:
            raise Unsafe("%s: empty directory refused: %s" % (what, rel_dir))
        for name in names:
            p = os.path.join(cur, name)
            st = os.lstat(p)
            rel = name if rel_dir == "." else rel_dir.replace(os.sep, "/") + "/" + name
            check_text(rel, "%s entry" % what)
            if stat.S_ISLNK(st.st_mode):
                raise Unsafe("%s: symlink refused: %s" % (what, rel))
            if not stat.S_ISREG(st.st_mode):
                raise Unsafe("%s: special file refused: %s" % (what, rel))
            if name.endswith((".pyc", ".pyo")):
                raise Unsafe("%s: compiled Python file refused: %s" % (what, rel))
            files.append(rel)
    if errors:
        raise Unsafe("%s: unreadable: %s" % (what, errors[0]))
    if not files:
        raise Unsafe("%s: no files" % what)
    return sorted(files)


def parse_sums(text, what="SHA256SUMS"):
    """Parse a ``sha256sum`` file into an ordered dict {relpath: hex}; duplicates and bad lines are refused."""
    out = {}
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines:
        raise Unsafe("%s: empty" % what)
    for i, line in enumerate(lines, 1):
        m = _SUMS_LINE_RE.match(line)
        if m is None:
            raise Unsafe("%s: malformed line %d" % (what, i))
        rel = m.group(2)
        check_text(rel, "%s path" % what)
        parts = rel.split("/")
        # Item 464 N-1: absolute, backslash, '.', '..' and empty components and a self entry are refused here.
        if rel.startswith("/") or "\\" in rel or any(p in ("", ".", "..") for p in parts) or rel == "SHA256SUMS":
            raise Unsafe("%s: unsafe path on line %d" % (what, i))
        if rel in out:
            raise Unsafe("%s: duplicate path on line %d" % (what, i))
        out[rel] = m.group(1)
    return out


def verify_sealed_kit(kit_dir, sums_sha256, entries=None, what="kit"):
    """Check a sealed kit read-only: SHA256SUMS digest, every entry re-hashed, exact file set.

    Returns a list of (check, ok, detail) rows; never raises for a mismatch, only for unsafe input.
    """
    rows = []
    base = check_dir(kit_dir, what)
    sums_path = os.path.join(base, "SHA256SUMS")
    raw = read_bytes(sums_path, 1 << 20, "%s SHA256SUMS" % what)
    digest = hashlib.sha256(raw).hexdigest()
    rows.append(("%s_sha256sums_digest" % what, digest == sums_sha256, digest[:12]))
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise Unsafe("%s: SHA256SUMS is not UTF-8" % what) from None
    sums = parse_sums(text, "%s SHA256SUMS" % what)
    if entries is not None:
        rows.append(("%s_entry_count" % what, len(sums) == entries, str(len(sums))))
    present = walk_exact(base, what)
    expected = sorted(list(sums) + ["SHA256SUMS"])
    extra = sorted(set(present) - set(expected))
    missing = sorted(set(expected) - set(present))
    rows.append(("%s_exact_file_set" % what, not extra and not missing,
                 "extra=%d missing=%d" % (len(extra), len(missing))))
    bad = 0
    for rel, want in sums.items():
        if rel in missing:
            bad += 1
            continue
        got, _ = sha256_file(os.path.join(base, *rel.split("/")), what="%s entry" % what)
        if got != want:
            bad += 1
    rows.append(("%s_entries_rehash" % what, bad == 0, "%d/%d ok" % (len(sums) - bad, len(sums))))
    return rows
