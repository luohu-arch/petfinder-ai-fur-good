"""Offline tests for the static /v54/ judge-killer UX bundle and scripts/v54_ux_verify.py.

stdlib unittest only; socket creation, create_connection and getaddrinfo are blocked for the whole module.
The committed bundle in web/v54/ is checked in place and never modified: every negative case mutates an
in-memory copy or a private temp copy (realpath'd, removed afterwards).

Run (isolated mode needs a file path, not -m with a package name):

    python3 -I -B -W error tests/test_v54_ux_bundle.py

Optional environment:
- V54_TRAIN_CSV: path to the competition train.csv; scans the bundle for all PetID/RescuerID values.
- V54_KIT_DIR: path to the sealed petfinder-v54-judge-killer-ux-kit v1.1.0; regenerates the bundle into a
  private temp dir and requires byte identity, and replays the kit-dir tamper cases on a temp copy.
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
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

COMP = Path(__file__).resolve().parent.parent
SCRIPT = COMP / "scripts" / "v54_ux_verify.py"
BUNDLE = COMP / "web" / "v54"
DOC = COMP / "docs" / "v54_judge_killer_ux.md"
BUDGET_MS = 25.0
N72K = 72 * 1024


def _load():
    spec = importlib.util.spec_from_file_location("t_v54_ux_verify", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = _load()
_REAL = (socket.socket, socket.create_connection, socket.getaddrinfo)


class _BlockedSocket(socket.socket):
    def __init__(self, *a, **k):
        raise OSError("network disabled in tests")


def _blocked(*a, **k):
    raise OSError("network disabled in tests")


def setUpModule():
    socket.socket = _BlockedSocket
    socket.create_connection = _blocked
    socket.getaddrinfo = _blocked


def tearDownModule():
    socket.socket, socket.create_connection, socket.getaddrinfo = _REAL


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


def _tmpdir(prefix):
    return os.path.realpath(tempfile.mkdtemp(prefix=prefix))


def _run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = V.main(argv)
    return rc, out.getvalue(), err.getvalue()


def _copy_comp(dst):
    """Copy the bundle, the cost summary and every frozen file into dst (a fake competition root)."""
    for rel in list(V.FROZEN) + ["%s/%s" % (V.BUNDLE_REL, n) for n in V.BUNDLE_FILES]:
        p = Path(dst) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(str(COMP / rel), str(p))


class TestSocketGuard(unittest.TestCase):
    def test_sockets_blocked(self):
        with self.assertRaises(OSError):
            socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", 9))
        with self.assertRaises(OSError):
            socket.getaddrinfo("localhost", 80)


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

    def test_html_parses_cleanly(self):
        toks, errs = V.parse_html(_files()["index.html"].decode("ascii"))
        self.assertEqual(errs, [])
        self.assertGreater(len(toks), 100)
        self.assertEqual(V.check_html(_files()["index.html"].decode("ascii")), [])

    def test_content_tri_lingual_roi_controls_awards(self):
        self.assertEqual(V.check_content(_files()), [])
        self.assertEqual(V.check_content(_files(), _cost()), [])

    def test_econ_reconciles_to_cost_summary(self):
        self.assertEqual(V.check_econ(_files(), _cost()), [])
        self.assertEqual(V.expected_econ(_cost())["net_usd"], "282.30")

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
        rc, out, err = _run_main(["check"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        self.assertEqual(json.loads(out)["verdict"], "V54_UX_BUNDLE_GO")

    def test_cli_refusals(self):
        for argv in ([], ["build"], ["check", "--nope", "x"], ["check", "--kit"],
                     ["check", "--kit", "a", "--kit", "b"]):
            rc, out, err = _run_main(argv)
            self.assertEqual(rc, 2, argv)
            self.assertEqual(out, "", argv)
            self.assertTrue(err.startswith("REFUSED:"), argv)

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
            files = _mut("app.js", "\n", "\n/* " + tok + " */\n")
            self.assertTrue(V.check_privacy(files), tok)

    def test_train_id_scan(self):
        ids = {"abc123def", "0123456789abcdef0123456789abcdef"}
        self.assertEqual(V.count_id_hits(_files(), ids), 0)
        files = _mut("app.js", "\n", "\nvar p = 'abc123def';\n")
        self.assertEqual(V.count_id_hits(files, ids), 1)

    def test_load_train_ids_requires_columns(self):
        tmp = _tmpdir("v54t.")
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
        tmp = _tmpdir("v54f.")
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


class TestR0I1Redos(unittest.TestCase):
    """R0 I-1: every regex and the HTML tokenizer stay linear on 72 KiB adversarial inputs."""

    PROBES = {
        "lt": "<" * N72K, "lt_on": "< on" * (N72K // 4), "all_a": "a" * N72K,
        "at_only": "a" * (N72K - 1) + "@", "script_unclosed": "<script>" * (N72K // 8),
        "script_open_attrs": "<script " * (N72K // 8), "tags": "<p a=b>" * (N72K // 7),
        "many_attrs": "<p a=b c d e f g h>" * (N72K // 19), "open_quote": '<p a="' * (N72K // 6),
        "numref": "&#" * (N72K // 2), "numref_zeros": "&#" + "0" * (N72K - 5) + "65;",
        "hexref": "&#x" + "1" * (N72K - 3), "js_u": "\\u" * (N72K // 2), "js_x": "\\x" * (N72K // 2),
        "js_ubrace": "\\u{" + "0" * (N72K - 3), "at": "@" * N72K, "a_at": "a@" * (N72K // 2),
        "at_a_dot": "@a." * (N72K // 3), "a_dot": "a." * (N72K // 2), "ip": "1." * (N72K // 2),
        "www": "www." * (N72K // 4), "http": "http:" * (N72K // 5), "slash": "/" * N72K,
        "comment": "<!--" * (N72K // 4), "end_script": "</script" * (N72K // 8),
        "script_near_close": "<script>" + "</scrip" * (N72K // 7), "hyphen": "a-" * (N72K // 2),
        "backslash": "\\" * N72K, "css_hex": "\\41 " * (N72K // 4), "amp": "&amp;" * (N72K // 5),
        "nospace_on": '<p x="1"onclick=1 ' * (N72K // 19), "users": "/users" * (N72K // 6),
    }

    def _best_ms(self, fn, arg):
        best = None
        for _ in range(5):
            t0 = time.perf_counter()
            fn(arg)
            dt = (time.perf_counter() - t0) * 1000.0
            best = dt if best is None else min(best, dt)
        return best

    def test_regexes_72k(self):
        for key, text in sorted(self.PROBES.items()):
            for rx in (V.EMAIL_RE, V.URL_RE, V.HOST_RE, V.IPV4_RE, V.HOME_RE):
                ms = self._best_ms(rx.findall, text)
                self.assertLessEqual(ms, BUDGET_MS, (key, rx.pattern[:40], ms))
            ms = self._best_ms(V.parse_html, text)
            self.assertLessEqual(ms, BUDGET_MS, (key, "parse_html", ms))

    def test_checks_72k(self):
        for key, text in sorted(self.PROBES.items()):
            for name in ("index.html", "app.js", "app.css"):
                files = {name: text.encode("ascii")}
                for fn in (V.check_offline, V.check_privacy, V.count_external_urls):
                    ms = self._best_ms(fn, files)
                    self.assertLessEqual(ms, BUDGET_MS, (key, name, fn.__name__, ms))

    def test_r0_pocs_9k_now_fast(self):
        for text in ("<" * 9216, "< on" * 2304, "a" * 9216, "a" * 9215 + "@", "<script>" * 1152,
                     "<script " * 1152):
            self.assertLessEqual(self._best_ms(V.EMAIL_RE.search, text), BUDGET_MS)
            self.assertLessEqual(self._best_ms(V.parse_html, text), BUDGET_MS)

    def test_adversarial_html_fails_closed(self):
        for key in ("lt", "lt_on", "script_unclosed", "script_open_attrs", "tags", "many_attrs",
                    "open_quote", "comment", "nospace_on"):
            _, errs = V.parse_html(self.PROBES[key])
            self.assertTrue(errs, key)

    def test_oversized_escapes_fail_closed(self):
        self.assertTrue(V.decode_view("index.html", self.PROBES["numref_zeros"])[1])
        self.assertTrue(V.decode_view("app.js", self.PROBES["js_ubrace"])[1])
        self.assertTrue(V.decode_view("app.js", self.PROBES["js_u"])[1])


class TestR0I2EmptyInputs(unittest.TestCase):
    """R0 I-2: empty flag values and empty/header-only CSVs are refused, never a silent GO."""

    def test_empty_flag_values_refused(self):
        for argv in (["check", "--train-csv", "", "--kit", ""], ["check", "--train-csv", ""],
                     ["check", "--kit", ""], ["check", "--kit", "   "], ["check", "--train-csv", "\t"]):
            rc, out, err = _run_main(argv)
            self.assertEqual(rc, 2, argv)
            self.assertEqual(out, "", argv)
            self.assertTrue(err.startswith("REFUSED:"), argv)

    def test_run_check_empty_strings_refused(self):
        for kw in ({"train_csv": ""}, {"kit_dir": ""}, {"train_csv": "  "}):
            with self.assertRaises(V.Refuse):
                V.run_check(**kw)

    def test_header_only_and_empty_csv_refused(self):
        tmp = _tmpdir("v54e.")
        try:
            for body in ("PetID,RescuerID\n", "", "PetID,RescuerID\n,\n"):
                p = os.path.join(tmp, "train.csv")
                with open(p, "w", encoding="utf-8", newline="") as fh:
                    fh.write(body)
                with self.assertRaises(V.Refuse):
                    V.load_train_ids(p)
                rc, out, err = _run_main(["check", "--train-csv", p])
                self.assertEqual(rc, 2, body)
                self.assertEqual(out, "", body)
        finally:
            shutil.rmtree(tmp)


class TestR0I3Symlinks(unittest.TestCase):
    """R0 I-3: leaf, ancestor and kit-dir symlinks, specials and extra kit files are refused."""

    def setUp(self):
        self.tmp = _tmpdir("v54s.")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_clean_copy_is_go(self):
        real = os.path.join(self.tmp, "real")
        _copy_comp(real)
        rep = V.run_check(comp=real)
        self.assertEqual(rep["verdict"], "V54_UX_BUNDLE_GO", rep["errors"])

    def test_ancestor_web_symlink_refused(self):
        real = os.path.join(self.tmp, "real")
        fake = os.path.join(self.tmp, "fake")
        _copy_comp(real)
        _copy_comp(fake)
        shutil.rmtree(os.path.join(fake, "web"))
        os.symlink(os.path.join(real, "web"), os.path.join(fake, "web"))
        with self.assertRaises(V.Refuse):
            V.run_check(comp=fake)
        with self.assertRaises(V.Refuse):
            V.read_bundle(os.path.join(fake, "web", "v54"))
        self.assertTrue(V.check_frozen(fake))
        with self.assertRaises(V.Refuse):
            V.load_train_ids(os.path.join(fake, "web", "data", "cost_summary.json"))

    def test_ancestor_v52_and_data_symlinks(self):
        real = os.path.join(self.tmp, "real")
        fake = os.path.join(self.tmp, "fake")
        _copy_comp(real)
        _copy_comp(fake)
        for sub in ("v52", "data"):
            shutil.rmtree(os.path.join(fake, "web", sub))
            os.symlink(os.path.join(real, "web", sub), os.path.join(fake, "web", sub))
        errs = V.check_frozen(fake)
        self.assertIn("web/v52 file set changed", errs)
        self.assertIn("frozen file changed: web/data/cost_summary.json", errs)
        with self.assertRaises(V.Refuse):
            V.run_check(comp=fake)

    def test_leaf_symlink_and_fifo(self):
        real = os.path.join(self.tmp, "real")
        _copy_comp(real)
        css = os.path.join(real, "web", "v54", "app.css")
        keep = os.path.join(self.tmp, "app.css")
        shutil.move(css, keep)
        os.symlink(keep, css)
        files = V.read_bundle(os.path.join(real, "web", "v54"))
        self.assertIsNone(files["app.css"])
        self.assertTrue(V.check_files(files))
        self.assertEqual(V.run_check(comp=real)["verdict"], "V54_UX_BUNDLE_NO_GO")
        cost = os.path.join(real, "web", "data", "cost_summary.json")
        os.unlink(cost)
        os.mkfifo(cost)
        with self.assertRaises(V.Refuse):
            V.run_check(comp=real)

    def test_symlinked_train_csv_refused(self):
        p = os.path.join(self.tmp, "t.csv")
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write("PetID,RescuerID\nabc123def,0123456789abcdef0123456789abcdef\n")
        self.assertEqual(len(V.load_train_ids(p)), 2)
        link = os.path.join(self.tmp, "link.csv")
        os.symlink(p, link)
        with self.assertRaises(V.Refuse):
            V.load_train_ids(link)
        d = os.path.join(self.tmp, "d")
        os.mkdir(d)
        os.symlink(self.tmp, os.path.join(d, "up"))
        with self.assertRaises(V.Refuse):
            V.load_train_ids(os.path.join(d, "up", "t.csv"))
        rc, _, err = _run_main(["check", "--train-csv", link])
        self.assertEqual(rc, 2)

    def test_kit_dir_pin_and_symlink_refused_without_kit(self):
        kit = os.path.join(self.tmp, "kit")
        os.mkdir(kit)
        with open(os.path.join(kit, "SHA256SUMS"), "w", encoding="ascii") as fh:
            fh.write("0" * 64 + "  petfinder_v54_ux_kit.py\n")
        with self.assertRaises(V.Refuse):
            V.verify_kit_dir(kit)
        link = os.path.join(self.tmp, "kitlink")
        os.symlink(kit, link)
        with self.assertRaises(V.Refuse):
            V.verify_kit_dir(link)


@unittest.skipUnless(os.environ.get("V54_KIT_DIR"), "V54_KIT_DIR not set")
class TestR0I3KitTamper(unittest.TestCase):
    def setUp(self):
        self.tmp = _tmpdir("v54k.")
        self.kit = os.path.join(self.tmp, "kit")
        os.mkdir(self.kit)
        src = os.environ["V54_KIT_DIR"]
        for name in ("SHA256SUMS", "README.md", "petfinder_v54_ux_kit.py", "test_petfinder_v54_ux_kit.py"):
            shutil.copyfile(os.path.join(src, name), os.path.join(self.kit, name))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_copy_verifies(self):
        self.assertEqual(sorted(V.verify_kit_dir(self.kit)),
                         ["README.md", "SHA256SUMS", "petfinder_v54_ux_kit.py", "test_petfinder_v54_ux_kit.py"])

    def test_extra_file_refused(self):
        with open(os.path.join(self.kit, "rogue_extra.py"), "w", encoding="ascii") as fh:
            fh.write("x = 1\n")
        with self.assertRaises(V.Refuse):
            V.verify_kit_dir(self.kit)

    def test_symlinked_kit_files_refused(self):
        other = os.path.join(self.tmp, "store")
        os.mkdir(other)
        for name in ("SHA256SUMS", "README.md", "petfinder_v54_ux_kit.py", "test_petfinder_v54_ux_kit.py"):
            shutil.move(os.path.join(self.kit, name), os.path.join(other, name))
            os.symlink(os.path.join(other, name), os.path.join(self.kit, name))
        with self.assertRaises(V.Refuse):
            V.verify_kit_dir(self.kit)

    def test_symlinked_kit_dir_refused(self):
        link = os.path.join(self.tmp, "kitlink")
        os.symlink(self.kit, link)
        with self.assertRaises(V.Refuse):
            V.verify_kit_dir(link)

    def test_tampered_kit_file_refused(self):
        p = os.path.join(self.kit, "README.md")
        with open(p, "ab") as fh:
            fh.write(b"x")
        with self.assertRaises(V.Refuse):
            V.verify_kit_dir(self.kit)


CSP_ESCAPED = V.CSP.replace("'", "&#x27;")
CSP_META = '<meta http-equiv="Content-Security-Policy" content="%s">' % CSP_ESCAPED
SCRIPT_TAG = '<script src="app.js" defer></script>'
CHARSET = '<meta charset="utf-8">'


class TestR0I4OfflineBypasses(unittest.TestCase):
    """R0 I-4: the 13 documented check_offline/count_external_urls false-pass mutations now fail."""

    CASES = (
        ("p01_js_protocol_relative_tld", "app.js", "\n", '\nvar u = "//evil.ru/p.js";\n', True),
        ("p02_js_protocol_relative_ipv4", "app.js", "\n", '\nvar u = "//1.2.3.4/exfil";\n', True),
        ("p03_js_spaced_fetch", "app.js", "\n", '\nfetch ("/exfil");\n', False),
        ("p04_nospace_handler", "index.html", "<main>", '<main id="x"onclick="alert(1)">', False),
        ("p05_slash_handler", "index.html", "<main>", '<main><img/onerror="alert(1)">', False),
        ("p06_nospace_style", "index.html", "<main>", '<main id="x"style="color:red">', False),
        ("p07_slash_style", "index.html", "<main>", '<main><div/style="color:red"></div>', False),
        ("p08_script_close_space", "index.html", "<main>", "<main><script>evil()</script >", False),
        ("p09_unclosed_script", "index.html", "</body>", "<script>evil()</body>", False),
        ("p10_data_src_spoof", "index.html", SCRIPT_TAG, '<script data-src="app.js" src="evil.js"></script>',
         False),
        ("p11_decoupled_csp_comment", "index.html", CSP_META,
         '<meta http-equiv="Content-Security-Policy" content="default-src *"><!-- content="%s" -->'
         % CSP_ESCAPED, False),
        ("p12_second_single_quote_csp", "index.html", CHARSET,
         CHARSET + "<meta http-equiv='Content-Security-Policy' content=\"default-src *\">", False),
        ("p13a_javascript_href", "index.html", "<main>", '<main><a href="javascript:alert(1)">x</a>', False),
        ("p13b_entity_refresh", "index.html", CHARSET,
         CHARSET + '<meta http-equiv="&#114;efresh" content="0;url=https&#x3a;&#x2f;&#x2f;evil.ru">', True),
    )

    def test_all_r0_pocs_fail_closed(self):
        for key, name, old, new, url in self.CASES:
            files = _mut(name, old, new)
            self.assertTrue(V.check_offline(files), key)
            if url:
                self.assertGreater(V.count_external_urls(files), 0, key)

    def test_extra_spoofs(self):
        for old, new in (
            (SCRIPT_TAG, '<script src="app.js" src="evil.js" defer></script>'),
            (SCRIPT_TAG, '<script src="app.js" defer>x()</script>'),
            ("<main>", '<main><base href="x">'),
            ("<main>", '<main><iframe src="x"></iframe>'),
            ("<main>", "<main><style>p{}</style>"),
            ("<main>", '<main><p ONCLICK="x()">'),
            ("<main>", '<main><p title="&#106;avascript&#58;x">'),
            ("<main>", "<main><p>a < b</p>"),
            (CSP_META, CSP_META.replace("http-equiv", "HTTP-EQUIV") + CSP_META),
            (CSP_META, ""),
        ):
            self.assertTrue(V.check_offline(_mut("index.html", old, new)), new[:60])

    def test_csp_must_precede_script_inside_head(self):
        files = _mut("index.html", CSP_META, "")
        files = dict(files)
        text = files["index.html"].decode("ascii").replace("<main>", "<main>" + CSP_META, 1)
        files["index.html"] = text.encode("ascii")
        self.assertTrue(V.check_offline(files))


class TestR0I5PrivacyAndDocs(unittest.TestCase):
    """R0 I-5: case and escape evasion in privacy/ID scans; the documented test command works under -I."""

    def test_uppercase_train_id(self):
        rid = "0123456789abcdef0123456789abcdef"
        files = _mut("app.js", "\n", "\nvar r = '%s';\n" % rid.upper())
        self.assertEqual(V.count_id_hits(files, {rid}), 1)
        self.assertEqual(V.count_id_hits(files, {rid.upper()}), 1)

    def test_escaped_train_id(self):
        files = _mut("app.js", "\n", "\nvar p = '\\u0061bc123def';\n")
        self.assertEqual(V.count_id_hits(files, {"abc123def"}), 1)
        files = _mut("index.html", "<main>", "<main><p>&#97;bc123def</p>")
        self.assertEqual(V.count_id_hits(files, {"abc123def"}), 1)

    def test_escaped_privacy_tokens(self):
        for tok in ('"\\u0078uluohu-alt"', '"a\\u0040b.org"', '"\\x2fUsers\\x2fx"', '"\\u{40}"+"x\\x40y.org"'):
            files = _mut("app.js", "\n", "\nvar s = %s;\n" % tok)
            self.assertTrue(V.check_privacy(files), tok)
        files = _mut("index.html", "<main>", "<main><p>a&#64;b.org</p>")
        self.assertTrue(V.check_privacy(files))
        files = _mut("app.css", "\n", "\n/* a\\40 b.org */\n")
        self.assertTrue(V.check_privacy(files))

    def test_uppercase_identity(self):
        files = _mut("app.js", "\n", "\n/* %s */\n" % ("XU" + "LUOHU-ALT"))
        self.assertTrue(V.check_privacy(files))

    def test_doc_command_is_runnable_under_isolated_mode(self):
        doc = DOC.read_text(encoding="ascii")
        self.assertNotIn("-m unittest tests.", doc)
        self.assertIn("python3 -I -B -W error tests/test_v54_ux_bundle.py", doc)
        self.assertIn("V54_TRAIN_CSV=", doc)
        self.assertIn("V54_KIT_DIR=", doc)


class TestN1Econ(unittest.TestCase):
    def test_econ_tamper_detected(self):
        files = _mut("app.js", '"net_usd":"282.30"', '"net_usd":"999.99"')
        self.assertTrue(V.check_econ(files, _cost()))
        self.assertTrue(V.check_content(files, _cost()))
        files = _mut("app.js", V.ECON_END, V.ECON_END + V.ECON_BEGIN)
        self.assertTrue(V.check_econ(files, _cost()))


def _time_ms(fn, arg, reps=5):
    """Best-of-reps (process_time ms, perf_counter ms) for fn(arg)."""
    cpu = wall = None
    for _ in range(reps):
        c0, w0 = time.process_time(), time.perf_counter()
        fn(arg)
        c1, w1 = time.process_time(), time.perf_counter()
        dc, dw = (c1 - c0) * 1000.0, (w1 - w0) * 1000.0
        cpu = dc if cpu is None else min(cpu, dc)
        wall = dw if wall is None else min(wall, dw)
    return cpu, wall


def _pad(prefix, fill="a"):
    return prefix + fill * ((N72K - len(prefix)) // len(fill))


class TestD1I1EntityBudget(unittest.TestCase):
    """D1-I-1: HTML references are capped before any decode (parse_html included); every 72 KiB entity
    and tag probe stays within 25 ms of CPU and wall time."""

    PROBES = {
        "72k_8192_attr": _pad('<p a="' + "&#1;" * 8192 + '">'),
        "attr_18k_numref_3": '<p a="' + "&#1;" * 18429 + '">',
        "attr_14k_numref_5": '<p a="' + "&#65;" * 14743 + '">',
        "html_8192_numref_body": _pad("&#1;" * 8192),
        "attr_cap_1024": _pad('<p a="' + "&#1114111;" * 1024 + '">', "<p>"),
        "attr_cap_1024_named": _pad('<p a="' + "&CounterClockwiseContourIntegral;" * 1024 + '">'),
        "body_cap_1024": _pad("&#x10FFFF;" * 1024, "<b>x</b>"),
        "attrs_cap_1024": _pad('<p a="&#65;">' * 1024),
        "dense_tags": _pad("", "<p>"),
        "dense_end_tags": _pad("", "</p>"),
        "dense_attr_tags": _pad("", '<p a="&#65;">'),
        "dense_text_tags": _pad("", "<b>x"),
        "amp_only": "&" * N72K,
        "amp_1025": _pad("&#65;" * 1025),
        "compact_comments": _pad("", "/*"),
        "compact_unterminated": _pad("/*", "x "),
        "compact_ws": _pad("", "window \n"),
        "import_words": _pad("", "import "),
        "line_cont": _pad("", "\\\n"),
        "line_cont_crlf": _pad("", "\\\r\n"),
    }

    def test_entity_cap_values(self):
        self.assertEqual(V.MAX_HTML_ESCAPES, 1024)
        self.assertEqual(V.MAX_ESCAPES, 2048)
        files = _files()
        self.assertLess(files["index.html"].count(b"&"), V.MAX_HTML_ESCAPES)
        self.assertLess(files["app.js"].count(b"\\"), V.MAX_ESCAPES)
        self.assertLess(files["app.css"].count(b"\\"), V.MAX_ESCAPES)

    def test_over_cap_refused_before_decode(self):
        for key in ("72k_8192_attr", "attr_18k_numref_3", "attr_14k_numref_5", "html_8192_numref_body",
                    "amp_only", "amp_1025"):
            text = self.PROBES[key]
            toks, errs = V.parse_html(text)
            self.assertEqual(toks, [], key)
            self.assertEqual(errs, ["too many character references"], key)
            self.assertTrue(V.decode_view("index.html", text)[1], key)
            self.assertTrue(V.check_offline({"index.html": text.encode("ascii")}), key)

    def test_72k_probes_within_budget_cpu_and_wall(self):
        fns = (V.parse_html, V.check_html)
        file_fns = (V.check_offline, V.check_privacy, V.count_external_urls)
        for key, text in sorted(self.PROBES.items()):
            self.assertLessEqual(len(text), N72K, key)
            for fn in fns:
                cpu, wall = _time_ms(fn, text)
                self.assertLessEqual(cpu, BUDGET_MS, (key, fn.__name__, "cpu", cpu))
                self.assertLessEqual(wall, BUDGET_MS, (key, fn.__name__, "wall", wall))
            for name in ("index.html", "app.js", "app.css"):
                files = {name: text.encode("ascii")}
                for fn in file_fns:
                    cpu, wall = _time_ms(fn, files)
                    self.assertLessEqual(cpu, BUDGET_MS, (key, name, fn.__name__, "cpu", cpu))
                    self.assertLessEqual(wall, BUDGET_MS, (key, name, fn.__name__, "wall", wall))
                ids = {"abc123def", "0123456789abcdef0123456789abcdef"}
                cpu, wall = _time_ms(lambda f: V.count_id_hits(f, ids), files)
                self.assertLessEqual(cpu, BUDGET_MS, (key, name, "count_id_hits", "cpu", cpu))
                self.assertLessEqual(wall, BUDGET_MS, (key, name, "count_id_hits", "wall", wall))


LC = "\\\n"  # JS/CSS LineContinuation: backslash + LF evaluates to the empty string


class TestD1I2LineContinuationAndImport(unittest.TestCase):
    """D1-I-2: \\<LF>, \\<CR>, \\<CRLF> decode to nothing; spaced/commented import(, window.open and
    document.cookie are seen."""

    def test_decode_line_continuations(self):
        for sep in ("\\\n", "\\\r", "\\\r\n", "\\\u2028"):
            self.assertEqual(V.decode_view("app.js", "fe%stch" % sep)[0], "fetch", repr(sep))
        for sep in ("\\\n", "\\\r", "\\\r\n", "\\\f"):
            self.assertEqual(V.decode_view("app.css", "u%srl(" % sep)[0], "url(", repr(sep))
        self.assertEqual(V.decode_view("app.js", "a\\nb")[0], "anb")
        self.assertEqual(V.decode_view("app.css", "\\41 b")[0], "Ab")

    def test_js_url_split(self):
        files = _mut("app.js", "\n", '\nvar u = "ht%stps:%s/%s/evil%s.ru/p.js";\n' % (LC, LC, LC, LC))
        self.assertGreater(V.count_external_urls(files), 0)
        self.assertTrue(V.check_offline(files))
        files = _mut("app.js", "\n", '\nvar u = "ht\\\r\ntps:\\\r\n/\\\r\n/evil.ru";\n')
        self.assertGreater(V.count_external_urls(files), 0)

    def test_js_fetch_split(self):
        files = _mut("app.js", "\n", '\nwindow["fe%stch"]("/exfil");\n' % LC)
        self.assertTrue(any("fetch" in e for e in V.check_offline(files)))

    def test_js_privacy_split(self):
        for tok in ('"xu%sluohu-alt"' % LC, '"a%s@%sb.org"' % (LC, LC), '"/Us%sers/x"' % LC):
            files = _mut("app.js", "\n", "\nvar s = %s;\n" % tok)
            self.assertTrue(V.check_privacy(files), tok)

    def test_js_train_id_split(self):
        rid = "0123456789abcdef0123456789abcdef"
        files = _mut("app.js", "\n", '\nvar r = "%s%s%s";\n' % (rid[:16], LC, rid[16:]))
        self.assertEqual(V.count_id_hits(files, {rid}), 1)

    def test_css_split(self):
        files = _mut("app.css", "\n", '\nb::after{content:"xu%sluohu-alt a%s@b.org"}\n' % (LC, LC))
        self.assertTrue(V.check_privacy(files))
        files = _mut("app.css", "\n", '\nb::after{content:"ht%stps:/%s/evil.ru"}\n' % (LC, LC))
        self.assertGreater(V.count_external_urls(files), 0)
        self.assertTrue(V.check_offline(files))

    def test_spaced_and_commented_api_tokens(self):
        for src in ('import ("./evil.js");', 'import\n("./evil.js");', 'import/**/("./evil.js");',
                    'import /* x */ ("./evil.js");', "var m = import.meta;", 'window .open("/x");',
                    'window\n.\nopen("/x");', "var c = document .cookie;", "var c = document/**/.cookie;",
                    'self.fetch ("/x");', 'im\\u0070ort ("./e.js");', 'imp%sort("./e.js");' % LC):
            files = _mut("app.js", "\n", "\n" + src + "\n")
            self.assertTrue(V.check_offline(files), src)

    def test_compact_view(self):
        self.assertEqual(V._compact("a /* b */ c\n.d"), "ac.d")
        self.assertEqual(V._compact("a /* never closed import("), "a/*neverclosedimport(")
        self.assertEqual(V._compact("x*/y/*z*/w"), "x*/yw")

    def test_committed_bundle_still_clean(self):
        self.assertEqual(V.check_offline(_files()), [])
        self.assertEqual(V.check_privacy(_files()), [])
        self.assertEqual(V.count_external_urls(_files()), 0)


HEAD_OPEN = "<head>\n"


class TestD1I3HeadBodyDifferential(unittest.TestCase):
    """D1-I-3: anything that would make a browser place the CSP meta in <body> fails closed."""

    def _bad(self, files, label):
        self.assertTrue(V.check_html(files["index.html"].decode("ascii")), label)
        self.assertTrue(V.check_offline(files), label)

    def test_div_before_csp_inside_head(self):
        self._bad(_mut("index.html", CSP_META, "<div></div>" + CSP_META), "div-before-csp")

    def test_head_moved_inside_body(self):
        text = _files()["index.html"].decode("ascii")
        h0 = text.index("<head>")
        h1 = text.index("</head>") + len("</head>")
        head = text[h0:h1]
        moved = text[:h0] + text[h1:]
        moved = moved.replace("<body>", "<body>" + head, 1)
        self._bad({"index.html": moved.encode("ascii")}, "head-in-body")

    def test_other_structure_breaks(self):
        for label, old, new in (
            ("text-before-csp", CSP_META, "x" + CSP_META),
            ("span-before-csp", CSP_META, "<span></span>" + CSP_META),
            ("p-in-head-after-csp", CSP_META, CSP_META + "<p></p>"),
            ("end-body-in-head", CSP_META, "</body>" + CSP_META),
            ("second-head", "<body>", "<head></head><body>"),
            ("second-body", "<main>", "<body><main>"),
            ("second-html", "<main>", "<html><main>"),
            ("link-before-csp", CSP_META, '<link rel="stylesheet" href="app.css">' + CSP_META),
            ("tag-after-html", "</html>", "</html><p>x</p>"),
            ("text-after-html", "</html>", "</html>x"),
            ("text-between-head-body", "<body>", "x<body>"),
            ("no-html-end", "</html>", ""),
            ("no-body-end", "</body>", ""),
            ("missing-html-start", '<html lang="en">', ""),
            ("missing-head-start", HEAD_OPEN, ""),
        ):
            self._bad(_mut("index.html", old, new), label)

    def test_committed_structure_ok(self):
        toks, errs = V.parse_html(_files()["index.html"].decode("ascii"))
        self.assertEqual(errs, [])
        self.assertIn(("text",), toks)
        self.assertEqual(V.check_html(_files()["index.html"].decode("ascii")), [])


class TestD1I4TrainCsv(unittest.TestCase):
    """D1-I-4: NUL bytes, csv.Error and duplicate header columns are refused (rc=2, empty stdout) on every
    Python, never a crash or a silent GO."""

    BODIES = (
        ("nul", b"PetID,RescuerID\nabc\x00def,123456\n"),
        ("nul_header", b"Pet\x00ID,RescuerID\nabc,123456\n"),
        ("dup_petid", b"PetID,PetID,RescuerID\nREALPET01,,REALRESC01\n"),
        ("dup_rescuer", b"PetID,RescuerID,RescuerID\nREALPET01,REALRESC01,\n"),
        ("dup_spaced", b"PetID, PetID,RescuerID\nREALPET01,x,REALRESC01\n"),
        ("huge_field", b"PetID,RescuerID\n" + b'"' + b"a" * 140000 + b'",b\n'),
        ("no_rescuer_values", b"PetID,RescuerID\nabc,\n"),
        ("no_pet_values", b"PetID,RescuerID\n,abc\n"),
    )

    def test_refused_uniformly(self):
        tmp = _tmpdir("v54c.")
        try:
            p = os.path.join(tmp, "train.csv")
            for label, body in self.BODIES:
                with open(p, "wb") as fh:
                    fh.write(body)
                with self.assertRaises(V.Refuse, msg=label):
                    V.load_train_ids(p)
                rc, out, err = _run_main(["check", "--train-csv", p])
                self.assertEqual(rc, 2, label)
                self.assertEqual(out, "", label)
                self.assertTrue(err.startswith("REFUSED:"), label)
        finally:
            shutil.rmtree(tmp)

    def test_valid_csv_keeps_both_columns(self):
        tmp = _tmpdir("v54c.")
        try:
            p = os.path.join(tmp, "train.csv")
            with open(p, "wb") as fh:
                fh.write(b"\xef\xbb\xbfName,PetID,Description,RescuerID\nx,abc123def,\"multi\nline\",r1\n"
                         b"y,p2,,r2\nshort\n")
            self.assertEqual(V.load_train_ids(p), {"abc123def", "p2", "r1", "r2"})
        finally:
            shutil.rmtree(tmp)

    def test_cli_main_catches_csv_error(self):
        orig = V.run_check

        def boom(**kw):
            raise V.csv.Error("synthetic")
        V.run_check = boom
        try:
            rc, out, err = _run_main(["check"])
        finally:
            V.run_check = orig
        self.assertEqual((rc, out), (2, ""))
        self.assertTrue(err.startswith("REFUSED:"))


class TestD1Notes(unittest.TestCase):
    """D1-N-1: strict JSON in check_manifest/check_econ/expected_econ. D1-N-2: count_id_hits fails closed
    when a decoded view is refused."""

    def _man(self, mutate):
        man = json.loads(_files()["MANIFEST.json"].decode("ascii"))
        mutate(man)
        files = dict(_files())
        files["MANIFEST.json"] = (json.dumps(man, indent=2, sort_keys=True) + "\n").encode("ascii")
        return files

    def test_manifest_strict(self):
        self.assertTrue(V.check_manifest(self._man(lambda m: m.update(extra=1)), _cost()))
        self.assertTrue(V.check_manifest(self._man(lambda m: m["files"]["app.css"].update(extra=1)), _cost()))
        files = dict(_files())
        raw = files["MANIFEST.json"].decode("ascii")
        dup = raw.replace('"identity"', '"identity": "luohu-arch",\n  "identity"', 1)
        files["MANIFEST.json"] = dup.encode("ascii")
        self.assertTrue(V.check_manifest(files, _cost()))
        files["MANIFEST.json"] = raw.replace('"bytes": 1346', '"bytes": NaN', 1).encode("ascii")
        self.assertTrue(V.check_manifest(files, _cost()))
        files["MANIFEST.json"] = raw.replace('"bytes": 1346', '"bytes": Infinity', 1).encode("ascii")
        self.assertTrue(V.check_manifest(files, _cost()))

    def test_bool_bytes_for_one_byte_file(self):
        man = json.loads(_files()["MANIFEST.json"].decode("ascii"))
        man["files"]["app.css"]["bytes"] = True
        man["files"]["app.css"]["sha256"] = V.sha256_bytes(b"x")
        files = dict(_files())
        files["app.css"] = b"x"
        files["MANIFEST.json"] = json.dumps(man).encode("ascii")
        self.assertTrue(any("app.css" in e for e in V.check_manifest(files, _cost())))

    def test_econ_duplicate_key_and_nan(self):
        files = _mut("app.js", '"net_usd":"282.30"', '"net_usd":"999.99","net_usd":"282.30"')
        self.assertTrue(V.check_econ(files, _cost()))
        cost = json.loads(_cost().decode("utf-8"))
        cost["assumptions"]["avg_donation_usd"] = float("nan")
        bad = json.dumps(cost).encode("utf-8")
        with self.assertRaises(ValueError):
            V.expected_econ(bad)
        self.assertTrue(V.check_econ(_files(), bad))
        dup = _cost().decode("utf-8").replace('"assumptions"', '"assumptions": {}, "assumptions"', 1)
        with self.assertRaises(ValueError):
            V.expected_econ(dup.encode("utf-8"))
        cost = json.loads(_cost().decode("utf-8"))
        cost["assumptions"]["avg_donation_usd"] = True
        with self.assertRaises(ValueError):
            V.expected_econ(json.dumps(cost).encode("utf-8"))

    def test_count_id_hits_fails_closed_on_escape_overflow(self):
        files = _mut("app.js", "\n", '\nvar s = "%s\\u0061bc123def";\n' % ("\\n" * 8200))
        self.assertGreaterEqual(V.count_id_hits(files, {"abc123def"}), 1)
        self.assertEqual(V.count_id_hits(_files(), {"abc123def"}), 0)


class TestD2I1CompactViews(unittest.TestCase):
    """D2-I-1: a "/*" inside a string (or a quote inside a regex literal) no longer blinds BANNED_COMPACT;
    an unterminated "/*" never discards the code after it; // line comments are stripped."""

    POCS = (
        'var s = "/*"; window .open("/exfil");',
        'var s = "/*"; var c = document .cookie;',
        'var a = "/*"; window\n.open("/exfil"); var c = document\n.cookie; var b = "*/";',
        'var a = "/*"; window/*x*/.open("/exfil");',
        'var r = /"/; var a = "/*"; window/*x*/.open("/exfil");',
        "var r = /'/; var a = '/*'; document/*y*/.cookie;",
        'var t = `/*`; window/*x*/.open("/exfil");',
        'window//x\n.open("/exfil")',
        'window//x\r.open("/exfil")',
        'window//x\\u2028.open("/exfil")',
        'window\\u00a0.open("/exfil"); var c = document\\ufeff.cookie;',
        'window /*x*/ .open("/exfil");',
        '/* never closed window.open("/exfil");',
        '/* never closed var c = document.cookie;',
        '/* never closed window .open("/exfil");',
        'var a = "x"; /* unterminated\nwindow .open("/exfil");',
    )

    def _with(self, src):
        return _mut("app.js", "\n", "\n" + src + "\n")

    def test_d2_i1_pocs_fail_closed(self):
        for src in self.POCS:
            files = self._with(src)
            errs = V.check_offline(files)
            self.assertTrue(any("window.open" in e or "document.cookie" in e for e in errs), (src, errs))

    def test_string_aware_view(self):
        f = V._strip_comments_string_aware
        self.assertEqual(f('a = "/*"; b/*x*/c'), 'a = "/*"; bc')
        self.assertEqual(f("a = '//'; b//c\nd"), "a = '//'; b\nd")
        self.assertEqual(f("a = `/*\n*/`; b"), "a = `/*\n*/`; b")
        self.assertEqual(f('a = "\\"/*"; b/**/c'), 'a = "\\"/*"; bc')
        self.assertEqual(f("x /* open\nwindow.open"), "x /* open\nwindow.open")
        self.assertEqual(f("x//y\u2029z"), "x\u2029z")
        self.assertEqual(f("a/b/**/c"), "a/bc")

    def test_innermost_view(self):
        f = V._strip_comments_innermost
        self.assertEqual(f('var r = /"/; var a = "/*"; w/*x*/.o'), 'var r = /"/; var a = "/*"; w.o')
        self.assertEqual(f("/* a /* b */ c */"), "/* a  c */")
        self.assertEqual(f("x*/y/*z*/w"), "x*/yw")
        self.assertEqual(f("a /* tail window.open"), "a /* tail window.open")
        self.assertEqual(f("/*/"), "/*/")
        self.assertEqual(f("/**/"), "")

    def test_compact_views_strip_whitespace(self):
        for v in V._compact_views('window /*x*/ .open("/a")\nwindow//x\n.open'):
            self.assertNotIn(" ", v)
            self.assertNotIn("\n", v)
        views = V._compact_views("window //x\n.open")
        self.assertIn("window.open", views[1])

    def test_committed_bundle_no_false_positive(self):
        self.assertEqual(V.check_offline(_files()), [])
        low = _files()["app.js"].decode("ascii").lower()
        for v in V._compact_views(low):
            for tok in V.BANNED_COMPACT:
                self.assertNotIn(tok, v)

    PROBES = {
        "dense_open": _pad("", "/*"),
        "dense_close": _pad("", "*/"),
        "dense_open_space": _pad("", "/* "),
        "dense_close_x": _pad("", "x*/"),
        "dense_slash": _pad("", "/"),
        "dense_line_comments": _pad("", "//\n"),
        "dense_sq": _pad("", "'"),
        "dense_dq": _pad("", '"'),
        "dense_bt": _pad("", "`"),
        "dense_bs": _pad("", "\\\\"),
        "dense_esc_sq": _pad("", "\\'"),
        "dense_esc_dq": _pad("", '\\"'),
        "dense_esc_bt": _pad("", "\\`"),
        "mix_a": _pad("", "/*'\"`*/"),
        "mix_b": _pad("", "'/*\"*/`"),
        "mix_c": _pad("", "\"/*\"*/"),
        "mix_d": _pad("", "/\"/*/"),
        "unterminated_comment": _pad("/*", "a"),
        "unterminated_comment_stars": _pad("/*", "*"),
        "unterminated_dq": _pad('"', "a"),
        "unterminated_bt_esc": _pad("`", "\\a"),
        "one_long_comment": _pad("/*", "a")[:-2] + "*/",
        "nested_opens_one_close": _pad("", "/*a")[:-2] + "*/",
    }

    def test_72k_compact_probes_within_budget_cpu_and_wall(self):
        fns = (V._compact_views, V._strip_comments_string_aware, V._strip_comments_innermost)
        for key, text in sorted(self.PROBES.items()):
            self.assertLessEqual(len(text), N72K, key)
            for fn in fns:
                cpu, wall = _time_ms(fn, text)
                self.assertLessEqual(cpu, BUDGET_MS, (key, fn.__name__, "cpu", cpu))
                self.assertLessEqual(wall, BUDGET_MS, (key, fn.__name__, "wall", wall))
            for name in ("index.html", "app.js", "app.css"):
                files = {name: text.encode("ascii")}
                for fn in (V.check_offline, V.check_privacy, V.count_external_urls):
                    cpu, wall = _time_ms(fn, files)
                    self.assertLessEqual(cpu, BUDGET_MS, (key, name, fn.__name__, "cpu", cpu))
                    self.assertLessEqual(wall, BUDGET_MS, (key, name, fn.__name__, "wall", wall))


class TestD2I2CssHexCrlf(unittest.TestCase):
    """D2-I-2: a CSS hex escape consumes a following CRLF as one whitespace."""

    def test_decode(self):
        self.assertEqual(V.decode_view("app.css", "\\75\r\nrl(")[0], "url(")
        self.assertEqual(V.decode_view("app.css", "\\75\nrl(")[0], "url(")
        self.assertEqual(V.decode_view("app.css", "\\75 rl(")[0], "url(")
        self.assertEqual(V.decode_view("app.css", "\\75\r\n\nrl(")[0], "u\nrl(")

    def test_url_poc(self):
        files = _mut("app.css", "\n", "\nb{background:\\75\r\nrl(x)}\n")
        self.assertTrue(any("url(" in e for e in V.check_offline(files)))
        files = _mut("app.css", "\n", "\nb{background:\\75\r\nrl(e\\2e\r\nru)}\n")
        self.assertGreaterEqual(V.count_external_urls(files), 1)
        self.assertTrue(V.check_offline(files))

    def test_identity_poc(self):
        files = _mut("app.css", "\n", '\nb::after{content:"xu\\6c\r\nuohu-alt"}\n')
        self.assertTrue(any("identity" in e for e in V.check_privacy(files)))

    def test_email_poc(self):
        files = _mut("app.css", "\n", '\nb::after{content:"a\\40\r\nb.org"}\n')
        self.assertTrue(any("email" in e for e in V.check_privacy(files)))


class TestD2N1CountUrlsFailsClosed(unittest.TestCase):
    def test_escape_overflow_counts(self):
        files = _mut("app.js", "\n", '\nvar s = "%s";\n' % ("\\" * 2049))
        self.assertGreaterEqual(V.count_external_urls(files), 1)
        files = _mut("app.js", "\n", '\nvar s = "%sht%stps:/%s/evil%s.ru";\n' % ("\\n" * 2049, LC, LC, LC))
        self.assertGreaterEqual(V.count_external_urls(files), 1)
        self.assertEqual(V.count_external_urls(_files()), 0)

    def test_doc_caps_current(self):
        doc = DOC.read_text(encoding="ascii")
        self.assertNotIn("8,192", doc)
        self.assertIn("1,024 `&` in\n  HTML or 2,048 `\\` in JS/CSS", doc)


class TestHygiene(unittest.TestCase):
    NEW = (SCRIPT, Path(__file__).resolve(), DOC)

    def test_zero_assert_statements(self):
        for path in (SCRIPT, Path(__file__).resolve()):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            self.assertEqual(sum(isinstance(n, ast.Assert) for n in ast.walk(tree)), 0, path.name)

    def test_new_files_ascii_lf_single_trailing_lf(self):
        for path in self.NEW:
            data = path.read_bytes()
            data.decode("ascii")
            self.assertNotIn(b"\r", data, path.name)
            self.assertNotIn(b"\t", data, path.name)
            self.assertTrue(data.endswith(b"\n") and not data.endswith(b"\n\n"), path.name)

    def test_no_commercial_identity_in_new_files(self):
        for path in self.NEW:
            self.assertNotIn(("xu" + "luohu").encode("ascii"), path.read_bytes().lower(), path.name)


@unittest.skipUnless(os.environ.get("V54_TRAIN_CSV"), "V54_TRAIN_CSV not set")
class TestTrainIds(unittest.TestCase):
    def test_zero_of_all_train_ids(self):
        ids = V.load_train_ids(os.environ["V54_TRAIN_CSV"])
        self.assertEqual(len(ids), 20588)
        self.assertEqual(V.count_id_hits(_files(), ids), 0)
        new = {p.name: p.read_bytes() for p in TestHygiene.NEW}
        self.assertEqual(V.count_id_hits(new, ids), 0)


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
