"""Offline tests for the static /v54/ judge-killer UX bundle and scripts/v54_ux_verify.py.

stdlib unittest only; sockets are blocked for the whole module. The committed bundle in web/v54/ is checked
in place and never modified: every negative case mutates an in-memory copy.

Optional environment:
- V54_TRAIN_CSV: path to the competition train.csv; scans the bundle for all PetID/RescuerID values.
- V54_KIT_DIR: path to the sealed petfinder-v54-judge-killer-ux-kit v1.1.0; regenerates the bundle into a
  private temp dir and requires byte identity.
"""

import ast
import contextlib
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
SCRIPT = COMP / "scripts" / "v54_ux_verify.py"
BUNDLE = COMP / "web" / "v54"


def _load():
    spec = importlib.util.spec_from_file_location("t_v54_ux_verify", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = _load()
_REAL_SOCKET = socket.socket


class _BlockedSocket(socket.socket):
    def __init__(self, *a, **k):
        raise OSError("network disabled in tests")


def setUpModule():
    socket.socket = _BlockedSocket


def tearDownModule():
    socket.socket = _REAL_SOCKET


def _files():
    return V.read_bundle(BUNDLE)


def _cost():
    return (COMP / V.COST_REL).read_bytes()


def _mut(name, old, new):
    files = dict(_files())
    text = files[name].decode("ascii")
    if old not in text:
        raise RuntimeError("fixture token not found: %r" % old)
    files[name] = text.replace(old, new, 1).encode("ascii")
    return files


class TestSocketGuard(unittest.TestCase):
    def test_sockets_blocked(self):
        with self.assertRaises(OSError):
            socket.socket(socket.AF_INET, socket.SOCK_STREAM)


class TestCommittedBundle(unittest.TestCase):
    def test_exact_file_set(self):
        self.assertEqual(sorted(_files()), ["MANIFEST.json", "app.css", "app.js", "index.html"])

    def test_pinned_kit_build(self):
        self.assertEqual(V.check_files(_files()), [])

    def test_manifest(self):
        self.assertEqual(V.check_manifest(_files(), _cost()), [])

    def test_offline_zero_external_urls(self):
        self.assertEqual(V.count_external_urls(_files()), 0)
        self.assertEqual(V.check_offline(_files()), [])

    def test_content_tri_lingual_roi_controls_awards(self):
        self.assertEqual(V.check_content(_files()), [])

    def test_privacy(self):
        self.assertEqual(V.check_privacy(_files()), [])

    def test_frozen_surfaces_unchanged(self):
        self.assertEqual(V.check_frozen(COMP), [])

    def test_full_check_go(self):
        rep = V.run_check()
        self.assertEqual(rep["errors"], [])
        self.assertEqual(rep["verdict"], "V54_UX_BUNDLE_GO")
        self.assertEqual(rep["external_urls"], 0)

    def test_cli_go(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = V.main(["check"])
        self.assertEqual(rc, 0)
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(json.loads(out.getvalue())["verdict"], "V54_UX_BUNDLE_GO")

    def test_cli_refusals(self):
        for argv in ([], ["build"], ["check", "--nope", "x"], ["check", "--kit"],
                     ["check", "--kit", "a", "--kit", "b"]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = V.main(argv)
            self.assertEqual(rc, 2, argv)
            self.assertEqual(out.getvalue(), "", argv)
            self.assertTrue(err.getvalue().startswith("REFUSED:"), argv)

    def test_manifest_declares_frozen_cost_pin(self):
        man = json.loads(_files()["MANIFEST.json"].decode("ascii"))
        self.assertEqual(man["source_cost_json_sha256"], V.FROZEN["web/data/cost_summary.json"])
        self.assertEqual(man["version"], "1.1.0")


class TestNegative(unittest.TestCase):
    def test_extra_or_missing_file(self):
        files = dict(_files())
        files["evil.js"] = b"x\n"
        self.assertTrue(V.check_files(files))
        files = dict(_files())
        del files["app.css"]
        self.assertTrue(V.check_files(files))

    def test_byte_change_detected(self):
        files = _mut("app.css", "\n", " \n")
        self.assertTrue(V.check_files(files))
        self.assertTrue(V.check_manifest(files, _cost()))

    def test_crlf_and_non_ascii(self):
        files = dict(_files())
        files["app.js"] = files["app.js"].replace(b"\n", b"\r\n", 1)
        self.assertTrue(any("CR" in e for e in V.check_files(files)))
        files = dict(_files())
        files["index.html"] = files["index.html"] + b"\xc3\xa9\n"
        self.assertTrue(any("non-ASCII" in e for e in V.check_files(files)))

    def test_external_urls_detected(self):
        for name, old, new in (
            ("index.html", 'href="app.css"', 'href="https://cdn.example.com/a.css"'),
            ("index.html", 'href="app.css"', 'href="//example.com/a.css"'),
            ("app.css", "\n", "\nb{background:url(http:\\/\\/x)}\n"),
            ("app.js", "\n", "\nvar u = 'www.example';\n"),
            ("app.js", "\n", "\nvar h = 'tracker.example.io';\n"),
        ):
            files = _mut(name, old, new)
            self.assertGreater(V.count_external_urls(files), 0, (name, new))
            self.assertTrue(V.check_offline(files), (name, new))

    def test_tracker_and_network_tokens(self):
        for tok in ("gtag('x');", "fetch('a');", "new WebSocket('a');", "navigator.sendBeacon('a');"):
            files = _mut("app.js", "\n", "\n" + tok + "\n")
            self.assertTrue(V.check_offline(files), tok)

    def test_csp_inline_handlers_and_scripts(self):
        self.assertTrue(V.check_offline(_mut("index.html", "default-src &#x27;none&#x27;", "default-src *")))
        self.assertTrue(V.check_offline(_mut("index.html", "<main>", '<main onclick="x()">')))
        self.assertTrue(V.check_offline(_mut("index.html", "<main>", '<main style="color:red">')))
        self.assertTrue(V.check_offline(_mut("index.html", "<main>", "<main><script>x()</script>")))
        self.assertTrue(V.check_offline(_mut("index.html", "<main>",
                                             '<main><meta http-equiv="refresh" content="0">')))

    def test_roi_and_awards_and_controls(self):
        self.assertTrue(V.check_content(_mut("index.html", "$282.30", "$999.99")))
        self.assertTrue(V.check_content(_mut("index.html", "<strong>Premium Feature</strong>",
                                             "<strong>Grand Prize</strong>")))
        self.assertTrue(V.check_content(_mut("index.html", 'data-control="C4"', 'data-control="C9"')))
        self.assertTrue(V.check_content(_mut("index.html", 'data-locale="zh-Hans"', 'data-locale="zh"')))

    def test_privacy_tokens(self):
        home = "/" + "Users" + "/someone/x"
        for tok in ("contact a.b@example.org now", home, "xu" + "luohu-alt"):
            files = _mut("app.js", "\n", "\n// " + tok + "\n")
            self.assertTrue(V.check_privacy(files), tok)

    def test_train_id_scan(self):
        ids = {"abc123def", "0123456789abcdef0123456789abcdef"}
        self.assertEqual(V.count_id_hits(_files(), ids), 0)
        files = _mut("app.js", "\n", "\nvar p = 'abc123def';\n")
        self.assertEqual(V.count_id_hits(files, ids), 1)

    def test_load_train_ids_requires_columns(self):
        tmp = tempfile.mkdtemp(prefix="v54t.")
        try:
            p = os.path.join(tmp, "t.csv")
            with open(p, "w", encoding="utf-8", newline="") as fh:
                fh.write("PetID,RescuerID,Name\nabc123def,0123456789abcdef0123456789abcdef,x\n")
            self.assertEqual(V.load_train_ids(p), {"abc123def", "0123456789abcdef0123456789abcdef"})
            with open(p, "w", encoding="utf-8", newline="") as fh:
                fh.write("A,B\n1,2\n")
            with self.assertRaises(V.Refuse):
                V.load_train_ids(p)
        finally:
            shutil.rmtree(tmp)

    def test_frozen_change_detected(self):
        tmp = tempfile.mkdtemp(prefix="v54f.")
        try:
            for rel in V.FROZEN:
                dst = Path(tmp) / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(str(COMP / rel), str(dst))
            self.assertEqual(V.check_frozen(tmp), [])
            (Path(tmp) / "web" / "v52" / "extra.js").write_bytes(b"x\n")
            self.assertTrue(V.check_frozen(tmp))
            (Path(tmp) / "web" / "v52" / "extra.js").unlink()
            p = Path(tmp) / "docs" / "v521_launch_card.md"
            p.write_bytes(p.read_bytes() + b"x")
            self.assertTrue(V.check_frozen(tmp))
        finally:
            shutil.rmtree(tmp)


class TestHygiene(unittest.TestCase):
    def test_zero_assert_statements(self):
        for path in (SCRIPT, Path(__file__).resolve()):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            self.assertEqual(sum(isinstance(n, ast.Assert) for n in ast.walk(tree)), 0, path.name)

    def test_new_files_ascii(self):
        for path in (SCRIPT, Path(__file__).resolve(), COMP / "docs" / "v54_judge_killer_ux.md"):
            path.read_bytes().decode("ascii")


@unittest.skipUnless(os.environ.get("V54_TRAIN_CSV"), "V54_TRAIN_CSV not set")
class TestTrainIds(unittest.TestCase):
    def test_zero_of_all_train_ids(self):
        ids = V.load_train_ids(os.environ["V54_TRAIN_CSV"])
        self.assertEqual(len(ids), 20588)
        self.assertEqual(V.count_id_hits(_files(), ids), 0)


@unittest.skipUnless(os.environ.get("V54_KIT_DIR"), "V54_KIT_DIR not set")
class TestRegeneration(unittest.TestCase):
    def test_byte_identical_regeneration(self):
        regen = V.regenerate(os.environ["V54_KIT_DIR"], COMP / V.COST_REL)
        self.assertEqual(sorted(regen), sorted(_files()))
        for name, data in sorted(_files().items()):
            self.assertEqual(regen[name], data, name)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestNodeCheck(unittest.TestCase):
    def test_app_js_parses(self):
        proc = subprocess.run([shutil.which("node"), "--check", str(BUNDLE / "app.js")],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
