"""Gate-3 static and ReDoS checks for the v5.2 launch preflight and the v5.3 card files (stdlib only)."""

import ast
import importlib.util
import re
import time
import unittest
from pathlib import Path

COMP = Path(__file__).resolve().parent.parent
NEW_PY = ("src/launch_guard_io.py", "src/v53_adoption_card.py", "scripts/v52_launch_preflight.py",
          "scripts/v53_adoption_card.py")
#: Every module the new files may import (all stdlib, on Python 3.9 to 3.13).
STDLIB_OK = frozenset(("__future__", "argparse", "csv", "hashlib", "importlib", "importlib.util", "io", "json",
                       "math", "os", "re", "stat", "sys", "types", "unicodedata", "zipfile", "pathlib"))
FORBIDDEN_IMPORTS = ("socket", "subprocess", "urllib", "http", "ssl", "ctypes", "asyncio", "multiprocessing",
                     "requests", "pickle", "marshal", "shelve")
BUDGET_MS = 40.0


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, COMP / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_PAYLOADS = {}


def payloads():
    """72 KiB payloads (built once): distinct BMP code points then 4,096 x U+FDFA, plus repeated-class runs."""
    if not _PAYLOADS:
        _PAYLOADS.update(_build_payloads())
    return _PAYLOADS


def _build_payloads():
    size = 72 * 1024
    distinct, cp = [], 0x20
    while len(distinct) < size - 4096:
        if not 0xD800 <= cp <= 0xDFFF:
            distinct.append(chr(cp))
        cp += 1
    out = {"distinct_bmp_fdfa": "".join(distinct) + "\ufdfa" * 4096}
    for name, unit in (("hex", "a"), ("digits", "1"), ("spaces", " "), ("quote_bs", '\\"'), ("brackets", "[{"),
                       ("not_x", "not  yet  "), ("email", "a.a@"), ("youtu", "https://youtu.be/"), ("p6", "P6 1 ")):
        out[name] = (unit * (size // len(unit) + 1))[:size]
    return out


def patterns():
    found = []
    for i, rel in enumerate(NEW_PY):
        mod = _load("g3_%d" % i, rel)
        for name in sorted(vars(mod)):
            v = getattr(mod, name)
            if isinstance(v, re.Pattern):
                found.append(("%s:%s" % (rel, name), v))
    return found


class TestStatic(unittest.TestCase):
    def test_no_assert_and_stdlib_only(self):
        for rel in NEW_PY:
            tree = ast.parse((COMP / rel).read_text(encoding="utf-8"))
            self.assertEqual(sum(isinstance(n, ast.Assert) for n in ast.walk(tree)), 0, rel)
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                for n in names:
                    self.assertIn(n, STDLIB_OK, "%s imports %s" % (rel, n))
                    self.assertFalse(any(n == f or n.startswith(f + ".") for f in FORBIDDEN_IMPORTS), n)

    def test_argparse_never_abbreviates(self):
        for rel in ("scripts/v52_launch_preflight.py", "scripts/v53_adoption_card.py"):
            src = (COMP / rel).read_text(encoding="utf-8")
            n_parsers = src.count("_Parser(prog=") + src.count("add_parser(")
            self.assertGreater(n_parsers, 1)
            self.assertEqual(src.count("allow_abbrev=False"), n_parsers, rel)

    def test_no_builtin_open_eval_or_exec_outside_the_pinned_checker(self):
        for rel in NEW_PY:
            tree = ast.parse((COMP / rel).read_text(encoding="utf-8"))
            calls = [n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
            self.assertNotIn("open", calls, rel)
            self.assertNotIn("eval", calls, rel)
            # exec is used once, on the sha256-pinned check_writeup_v52.py bytes.
            self.assertEqual(calls.count("exec"), 1 if rel == "scripts/v52_launch_preflight.py" else 0, rel)


class TestReDoS(unittest.TestCase):
    def test_all_module_regexes_linear_under_40ms(self):
        pats = patterns()
        self.assertGreaterEqual(len(pats), 15)
        worst = (0.0, "")
        for label, pat in pats:
            for pname, text in payloads().items():
                subject = text.encode("utf-8")[:72 * 1024] if isinstance(pat.pattern, bytes) else text
                for op in ("search", "findall", "fullmatch"):
                    t = time.perf_counter()
                    getattr(pat, op)(subject)
                    ms = (time.perf_counter() - t) * 1000
                    if ms > worst[0]:
                        worst = (ms, "%s %s %s" % (label, pname, op))
                    self.assertLess(ms, BUDGET_MS, "%s %s %s %.3f ms" % (label, pname, op, ms))

    def test_guard_pipelines_under_40ms(self):
        gio = _load("g3_gio", "src/launch_guard_io.py")
        card = _load("g3_card", "src/v53_adoption_card.py")
        for pname, text in payloads().items():
            t = time.perf_counter()
            try:
                gio.check_text(text)
            except gio.Unsafe:
                pass
            try:
                gio.depth_ok(text)
            except gio.Unsafe:
                pass
            card.wrap_text(text[:4096], 24, 936, 4)
            ms = (time.perf_counter() - t) * 1000
            self.assertLess(ms, BUDGET_MS, "%s %.3f ms" % (pname, ms))


if __name__ == "__main__":
    unittest.main()
