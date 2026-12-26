"""Adversarial tests for scripts/check_writeup_v52.py (Item 437 review I-1, I-2, N-2). Stdlib only, 0 network.

Every CLI run goes through a small wrapper that disables sockets before running the script, so the gate is
also shown to need no network. Run with:
  python3 -B -W error -m unittest tests.test_check_writeup_v52      (from competitions/petfinder-ai-fur-good)
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
SCRIPT = COMP / "scripts" / "check_writeup_v52.py"
WRITEUP = COMP / "writeup" / "WRITEUP_V52.md"

_spec = importlib.util.spec_from_file_location("check_writeup_v52_under_test", SCRIPT)
cw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cw)

# Runs the script as __main__ with socket creation disabled.
WRAPPER = (
    "import runpy, socket, sys\n"
    "def _no_net(*a, **k):\n"
    "    raise OSError('network disabled in tests')\n"
    "socket.socket = _no_net\n"
    "socket.create_connection = _no_net\n"
    "script = sys.argv[1]\n"
    "sys.argv = [script] + sys.argv[2:]\n"
    "runpy.run_path(script, run_name='__main__')\n"
)


def run_cli(*args, optimize=False, timeout=20):
    flags = ["-B", "-W", "error"] + (["-O"] if optimize else [])
    env = {k: v for k, v in os.environ.items() if k != "PYTHONWARNINGS"}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([sys.executable, *flags, "-c", WRAPPER, str(SCRIPT), *args], env=env,
                          capture_output=True, text=True, timeout=timeout)


def filled(text, video="https://youtu.be/AbCdEfGhIjK"):
    return (text.replace("[[PENDING_V52_VIDEO_URL]]", video)
                .replace("[[PENDING_V52_CODE_COMMIT]]", "0123456789ab")
                .replace("[[PENDING_V52_KEY_COUNT]]", "402"))


class _Sandbox(unittest.TestCase):
    def setUp(self):
        self._real_socket = socket.socket
        socket.socket = self._no_net
        # Deliberately unresolved: on macOS this sits under the canonical /var alias, which must stay allowed.
        self.td = Path(tempfile.mkdtemp(prefix="cw52-"))
        self.text = WRITEUP.read_text(encoding="utf-8")

    def tearDown(self):
        socket.socket = self._real_socket
        shutil.rmtree(self.td, ignore_errors=True)

    @staticmethod
    def _no_net(*a, **k):
        raise OSError("network disabled in tests")

    def write(self, name, data):
        p = self.td / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode("utf-8")
        p.write_bytes(data)
        return p


class CliI1(unittest.TestCase):
    def test_pre_release_passes(self):
        r = run_cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('"ok": true', r.stdout)
        self.assertIn('"words": 1486', r.stdout)

    def test_launched_fails_with_pending_placeholders(self):
        r = run_cli("--launched")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("pending placeholders left", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(r.stdout, "")

    def test_launched_fails_under_optimize(self):
        r = run_cli("--launched", optimize=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("pending placeholders left", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_unknown_flags_typos_and_positionals_exit_2(self):
        bad = (["--bogus"], ["--launch"], ["--launche"], ["--launched=false"], ["--launched=true"], ["-l"],
               [".." + "/etc/passwd"], ["writeup/WRITEUP_V52.md"], ["--launched", "extra"], ["--", "--launched"])
        for args in bad:
            for opt in (False, True):
                with self.subTest(args=args, optimize=opt):
                    r = run_cli(*args, optimize=opt)
                    self.assertEqual(r.returncode, 2, f"{args}: {r.stdout} {r.stderr}")
                    self.assertEqual(r.stdout, "")

    def test_help_is_the_only_other_zero_exit(self):
        r = run_cli("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("--launched", r.stdout)

    def test_check_never_uses_assert(self):
        src = SCRIPT.read_text(encoding="utf-8")
        self.assertNotRegex(src, r"(?m)^\s*assert\b")
        self.assertIn("allow_abbrev=False", src)


class FileSafetyI2(_Sandbox):
    def test_copy_under_tmp_alias_passes(self):
        p = self.write("ok/WRITEUP_V52.md", self.text)
        self.assertTrue(cw.check(p)["ok"])
        self.assertTrue(cw.check(str(p))["ok"])

    def test_symlinked_file_refused(self):
        p = self.write("real/WRITEUP_V52.md", self.text)
        link = self.td / "link.md"
        os.symlink(p, link)
        with self.assertRaisesRegex(cw.GateError, "symlink"):
            cw.check(link)
        os.symlink(WRITEUP, self.td / "repo-link.md")
        with self.assertRaisesRegex(cw.GateError, "symlink"):
            cw.check(self.td / "repo-link.md")

    def test_symlinked_parent_refused(self):
        self.write("real/WRITEUP_V52.md", self.text)
        os.symlink(self.td / "real", self.td / "dirlink")
        with self.assertRaisesRegex(cw.GateError, "symlinked parent"):
            cw.check(self.td / "dirlink" / "WRITEUP_V52.md")

    def test_dotdot_traversal_refused(self):
        self.write("a/WRITEUP_V52.md", self.text)
        (self.td / "b").mkdir()
        with self.assertRaisesRegex(cw.GateError, r"'\.\.'"):
            cw.check(self.td / "b" / ".." / "a" / "WRITEUP_V52.md")
        with self.assertRaisesRegex(cw.GateError, r"'\.\.'"):
            cw.check(str(self.td) + "/b/../a/WRITEUP_V52.md")

    def test_nul_and_bytes_paths_refused(self):
        with self.assertRaisesRegex(cw.GateError, "NUL"):
            cw.check(str(self.td) + "/x\x00.md")
        with self.assertRaisesRegex(cw.GateError, "bytes"):
            cw.check(os.fsencode(str(WRITEUP)))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no FIFOs on this platform")
    def test_fifo_refused_without_hanging(self):
        fifo = self.td / "pipe.md"
        os.mkfifo(fifo)
        t0 = time.perf_counter()
        with self.assertRaisesRegex(cw.GateError, "not a regular file"):
            cw.check(fifo)
        self.assertLess(time.perf_counter() - t0, 1.0)
        # Same check in a fresh interpreter with a hard timeout, so a regression cannot hang the suite.
        code = ("import importlib.util, sys\n"
                "s = importlib.util.spec_from_file_location('m', sys.argv[1]); m = importlib.util.module_from_spec(s)\n"
                "s.loader.exec_module(m)\n"
                "try:\n    m.check(sys.argv[2])\nexcept m.GateError:\n    sys.exit(7)\n")
        r = subprocess.run([sys.executable, "-B", "-W", "error", "-c", code, str(SCRIPT), str(fifo)],
                           capture_output=True, text=True, timeout=5)
        self.assertEqual(r.returncode, 7, r.stderr)

    def test_directory_refused(self):
        (self.td / "dir.md").mkdir()
        with self.assertRaisesRegex(cw.GateError, "not a regular file"):
            cw.check(self.td / "dir.md")

    def test_device_refused(self):
        if not os.path.exists("/dev/null"):
            self.skipTest("no /dev/null")
        with self.assertRaisesRegex(cw.GateError, "not a regular file"):
            cw.check("/dev/null")

    def test_oversize_refused(self):
        p = self.write("big.md", self.text + "\n" + "x" * (cw.MAX_BYTES + 1 - len(self.text.encode("utf-8"))))
        self.assertGreater(p.stat().st_size, 262_144)
        with self.assertRaisesRegex(cw.GateError, "too large"):
            cw.check(p)
        at_cap = self.write("cap.md", b"a" * cw.MAX_BYTES)
        with self.assertRaisesRegex(cw.GateError, "missing citations"):
            cw.check(at_cap)

    def test_non_utf8_refused(self):
        p = self.write("bad.md", self.text.encode("utf-8") + b"\xff\xfe\x80\x81")
        with self.assertRaisesRegex(cw.GateError, "UTF-8"):
            cw.check(p)

    def test_missing_file_is_os_error(self):
        with self.assertRaises(OSError):
            cw.check(self.td / "nope.md")


class RegexN2(_Sandbox):
    def test_fourteen_char_youtube_id_rejected(self):
        self.assertTrue(cw.evaluate(filled(self.text), launched=True)["ok"])
        with self.assertRaisesRegex(cw.GateError, "malformed YouTube link"):
            cw.evaluate(filled(self.text, "https://youtu.be/AbCdEfGhIjK999"), launched=True)
        with self.assertRaisesRegex(cw.GateError, "malformed YouTube link"):
            cw.evaluate(filled(self.text, "https://youtu.be/AbCdEf"), launched=True)
        self.assertEqual(cw.YOUTUBE.findall("https://youtu.be/AbCdEfGhIjK999"), [])
        self.assertEqual(cw.YOUTUBE.findall("https://youtu.be/AbCdEfGhIjK)."), ["https://youtu.be/AbCdEfGhIjK"])

    def test_launched_needs_a_new_video(self):
        with self.assertRaisesRegex(cw.GateError, "new v5.2 YouTube link"):
            cw.evaluate(filled(self.text, "https://youtu.be/rQQIAKekwXc"), launched=True)

    def test_forbidden_reports_the_offending_substring(self):
        samples = ["/" + "Users" + "/someone", "/" + "home" + "/someone", "a" + "@" + "example.org",
                   "xu" + "luohu", "Cl" + "aude", "Anth" + "ropic", "GPT" + "-4", "Gem" + "ini",
                   "sc" + "ammer", "fr" + "aud", "fa" + "ke", "che" + "at"]
        for s in samples:
            with self.subTest(s=s):
                hits = cw.FORBIDDEN.findall("x " + s + " y")
                self.assertTrue(hits and all(hits), hits)
                with self.assertRaises(cw.GateError) as ctx:
                    cw.evaluate(self.text + "\n" + s + "\n")
                self.assertIn("forbidden content", str(ctx.exception))
                self.assertNotIn("['']", str(ctx.exception))
        self.assertEqual(cw.FORBIDDEN.groups, 0)

    def test_redos_72_kib_under_40_ms(self):
        n = 72 * 1024
        payloads = {
            "plain": "a" * n,
            "spaces": " " * n,
            "email-ish": ("@a." * (n // 3)),
            "email-long": "@" + "a." * (n // 2),
            "youtube": "https://youtu.be/" + "a" * n,
            "youtube-many": "https://youtu.be/" * (n // 17),
            "pending": "[[PENDING_" + "A" * n,
            "pending-many": "[[PENDING_A" * (n // 11),
            "words": "ab " * (n // 3),
            "nested-brackets": "[" * n,
        }
        for name, text in payloads.items():
            for launched in (False, True):
                with self.subTest(payload=name, launched=launched):
                    t0 = time.perf_counter()
                    with self.assertRaises(cw.GateError):
                        cw.evaluate(text, launched=launched)
                    ms = (time.perf_counter() - t0) * 1000
                    self.assertLess(ms, 40.0, f"{name}: {ms:.3f} ms")

    def test_pre_release_and_launched_parity_on_writeup(self):
        pre = cw.check(WRITEUP)
        self.assertEqual(pre["words"], 1486)
        self.assertEqual(pre["pending"], sorted(cw.PRE_RELEASE_PLACEHOLDERS))
        with self.assertRaisesRegex(cw.GateError, "pending placeholders left"):
            cw.check(WRITEUP, launched=True)
        done = cw.evaluate(filled(self.text), launched=True)
        self.assertEqual(done["pending"], [])
        self.assertEqual(done["required_citations"], pre["required_citations"])
        self.assertEqual(cw.evaluate(filled(self.text), launched=False)["pending"], [])
        with self.assertRaisesRegex(cw.GateError, "unexpected placeholders"):
            cw.evaluate(self.text + "\n[[PENDING_OTHER]]\n")


if __name__ == "__main__":
    unittest.main()
