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
