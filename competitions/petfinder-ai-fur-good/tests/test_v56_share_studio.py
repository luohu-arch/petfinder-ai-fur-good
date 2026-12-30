"""Unit tests for scripts/v56_share_studio.py (PetFinder v5.6 browser share studio, Item 763). Stdlib unittest only.

The verifier is loaded from its file as a private module. Every gate runs on the real tree and on mutations, in
memory (verify_files) and on disk (temporary copies under /private/tmp/i763.*, removed by the tests): XSS sinks,
CDN and external URLs, inline handlers, PII, honesty-label tampering, manifest and frozen-pin drift, symlinks,
hard links, wrong case, extra files and train-ID leaks. Train IDs here are synthetic letters-only strings with a
'qz'/'qr' prefix (real IDs are hex), so no real ID appears. Nothing is printed on success.
"""

import contextlib
import importlib.util
import io
import os
import shutil
import tempfile
import unittest

COMP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(COMP, "scripts", "v56_share_studio.py")
TMP_BASE = "/private/tmp" if os.path.isdir("/private/tmp") else os.path.realpath(tempfile.gettempdir())
REAL_CSV = os.path.join(COMP, "data", "raw", "train.csv")


def _load():
    spec = importlib.util.spec_from_file_location("v56_share_studio_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


S = _load()
LETTERS = "abcdefghijklmnopqrstuvwxyz"


def _word(i, width):
    out = []
    for _ in range(width):
        out.append(LETTERS[i % 26])
        i //= 26
    return "".join(out)


def syn_pet(i):
    return "qz" + _word(i, 7)


def syn_rescuer(i):
    return "qr" + _word(i, 30)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    rc = S.run_cli(list(argv), out, err)
    return rc, out.getvalue(), err.getvalue()


def real_files():
    fs, files = S.read_tree(COMP)
    return fs, files


class Tmp:
    """A temporary component directory holding copies of every file the verifier reads."""

    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="i763.", dir=TMP_BASE)
        self.comp = os.path.join(self.root, "comp")
        rels = [S.STUDIO + "/" + n for n in S.STUDIO_NAMES] + sorted(S.FROZEN) + list(S.OWN)
        for rel in rels:
            dst = os.path.join(self.comp, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(os.path.join(COMP, rel), dst)

    def path(self, rel):
        return os.path.join(self.comp, rel)

    def write(self, rel, data):
        with open(self.path(rel), "wb") as f:
            f.write(data)

    def read(self, rel):
        with open(self.path(rel), "rb") as f:
            return f.read()

    def reseal(self):
        files = dict((n, self.read(S.STUDIO + "/" + n)) for n in S.ASSETS)
        self.write(S.STUDIO + "/" + S.MANIFEST, S.manifest_bytes(files))

    def csv(self, n_resc=5595, n_pets=14993):
        p = os.path.join(self.root, "train.csv")
        rows = ["Type,RescuerID,PetID"]
        for i in range(n_pets):
            rows.append("1,%s,%s" % (syn_rescuer(i % n_resc), syn_pet(i)))
        for i in range(n_pets, n_resc):
            rows.append("1,%s,%s" % (syn_rescuer(i), syn_pet(0)))
        with open(p, "w", encoding="utf-8") as f:
            f.write("\n".join(rows) + "\n")
        return p

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.t = Tmp()

    def tearDown(self):
        self.t.close()

    def verify(self, *extra):
        rc, out, err = run(["verify", "--comp-dir", self.t.comp] + list(extra))
        return rc, (S.json.loads(out) if out else None), err


class RealTreeTests(unittest.TestCase):
    def test_real_tree_go_and_deterministic(self):
        rc1, out1, err1 = run(["verify"])
        rc2, out2, err2 = run(["verify"])
        self.assertEqual((rc1, rc2, err1, err2), (0, 0, "", ""))
        self.assertEqual(out1, out2)
        rep = S.json.loads(out1)
        self.assertEqual(rep["status"], "SHARE_STUDIO_GO")
        self.assertEqual(rep["findings"], [])
        self.assertEqual(rep["video_status"], "MP4_HOLD_PENDING_KOKORO")
        self.assertEqual(rep["translation_status"], "NEEDS_NATIVE_REVIEW")
        self.assertEqual(rep["identity"], "academic")

    def test_real_manifest_canonical(self):
        fs, files = real_files()
        self.assertEqual(fs, [])
        studio = dict((n, files[S.STUDIO + "/" + n]) for n in S.ASSETS)
        self.assertEqual(files[S.STUDIO + "/" + S.MANIFEST], S.manifest_bytes(studio))

    def test_real_frozen_pins(self):
        _fs, files = real_files()
        self.assertEqual(len(files["web/v56/MANIFEST.json"]), 823)
        self.assertTrue(S.sha256(files["web/v56/MANIFEST.json"]).startswith("1dd9ac582f8a"))
        m = files["web/v56/model_v51.js"]
        self.assertTrue(S.sha256(m[28:28 + 249087]).startswith("bf84f90a4bc8"))

    def test_real_train_csv_zero_hits_if_present(self):
        if not os.path.isfile(REAL_CSV):
            self.skipTest("train.csv not in this checkout")
        rc, out, _err = run(["verify", "--train-csv", REAL_CSV])
        rep = S.json.loads(out)
        self.assertEqual((rc, rep["train_ids_checked"], rep["train_id_hits"]), (0, 20588, 0))

    def test_matrix_go_and_deterministic(self):
        rc1, out1, _ = run(["simulate-matrix"])
        rc2, out2, _ = run(["simulate-matrix"])
        self.assertEqual((rc1, rc2), (0, 0))
        self.assertEqual(out1, out2)
        rep = S.json.loads(out1)
        self.assertEqual(rep["status"], "MATRIX_GO")
        self.assertGreaterEqual(rep["scenarios"], 50)
        self.assertEqual([r["scenario"] for r in rep["rows"] if not r["ok"]], [])

    def test_redos_bench(self):
        rc, out, _ = run(["redos-bench"])
        rep = S.json.loads(out)
        self.assertEqual(rc, 0, out)
        self.assertLessEqual(rep["worst_ms"], 25.0)
        self.assertGreaterEqual(rep["probes"], 20)


class MemoryGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _fs, cls.files = real_files()

    def codes(self, files, ids=None):
        return S.codes(S.verify_files(files, ids))

    def js(self, new):
        return S._js(self.files, S.ANCHOR_JS, S.ANCHOR_JS + new)

    def html(self, new):
        return S._html(self.files, S.ANCHOR_HTML, S.ANCHOR_HTML + new)

    def test_baseline(self):
        self.assertEqual(self.codes(self.files), [])

    def test_each_js_sink_refused(self):
        for sink in ("x.innerHTML = s;", "x.outerHTML = s;", "x.insertAdjacentHTML(a, s);", "document.write(s);",
                     "eval(s);", "new Function(s);", "setTimeout(s, 1);", "setInterval(f, 9);", "fetch(u);",
                     "x.onerror = f;", "x.onload= f;", "new Worker(u);", "sessionStorage.k = 1;", "x.srcdoc = s;",
                     "new DOMParser();", "window[k]();", "import(u);", "location.assign(u);"):
            with self.subTest(sink=sink):
                self.assertIn("XSS_SINK", self.codes(self.js("    " + sink + "\n")))

    def test_handler_comparison_is_not_assignment(self):
        self.assertFalse(S._handler_assign("if (a.onx == b) {}"))
        self.assertTrue(S._handler_assign("a.onx = b"))
        self.assertFalse(S._handler_assign("a.on = b"))

    def test_external_urls_refused(self):
        for u in ("https://cdn.example.net/a.js", "http://x.test", "//unpkg.com/a", "www.example.org",
                  "data:text/html,x", "blob:abc", "mailto:x", "fonts.googleapis.com"):
            with self.subTest(u=u):
                self.assertIn("EXTERNAL_URL", self.codes(self.js("    const u = \"" + u + "\";\n")))

    def test_policy_literals_are_not_urls(self):
        self.assertIn(S.SVG_NS_LITERAL, self.files[S.STUDIO + "/share_studio.js"].decode("ascii"))
        self.assertEqual(self.codes(self.js("    const t = [\"://\", \"http\", \"www.\"];\n")), [])

    def test_inline_handlers_and_style(self):
        self.assertIn("INLINE_HANDLER", self.codes(S._html(self.files, S.ANCHOR_HTML, "<h1 onfocus=\"x\">a</h1>\n")))
        self.assertIn("INLINE_HANDLER", self.codes(S._html(self.files, S.ANCHOR_HTML, "<h1\nOnClick=\"x\">a</h1>\n")))
        self.assertIn("INLINE_STYLE", self.codes(S._html(self.files, S.ANCHOR_HTML, "<h1 style=\"x\">a</h1>\n")))

    def test_html_disallowed_tags(self):
        for tag in ("<img src=\"a.png\">", "<iframe></iframe>", "<object></object>", "<embed>", "<base href=\"x\">",
                    "<style>p{}</style>", "<svg></svg>", "<script>x()</script>"):
            with self.subTest(tag=tag):
                got = self.codes(self.html(tag + "\n"))
                self.assertTrue(set(got) & {"HTML_TAG", "HTML_STRUCTURE", "EXTERNAL_URL"}, got)

    def test_html_href_allowlist(self):
        self.assertIn("EXTERNAL_URL", self.codes(self.html("<p><a href=\"evil.html\">x</a></p>\n")))
        self.assertIn("EXTERNAL_URL", self.codes(self.html("<p><a href=\"javascript:x\">x</a></p>\n")))

    def test_html_csp_and_structure(self):
        f = S._html(self.files, "connect-src 'none';", "connect-src *;")
        self.assertIn("HTML_CSP", self.codes(f))
        f = S._html(self.files, "<script src=\"share_studio.js\" defer></script>\n", "")
        self.assertIn("HTML_STRUCTURE", self.codes(f))

    def test_pii_refused(self):
        self.assertIn("PII_EMAIL", self.codes(self.html("<p>pet&#64;x or pet" + chr(64) + "x</p>\n")))
        self.assertIn("PII_NUMBER", self.codes(self.html("<p>call 012 345 6789</p>\n")))
        self.assertIn("PII_EMAIL", self.codes(S._css(self.files, S.ANCHOR_CSS, S.ANCHOR_CSS + "@x {}\n")))

    def test_digit_run(self):
        self.assertTrue(S._digit_run("012-345 6789"))
        self.assertFalse(S._digit_run("RM 100,000 and 1080 x 1350"))

    def test_honesty_label_tamper(self):
        f = S._js(self.files, "const MP4_HOLD = \"MP4_HOLD_PENDING_KOKORO\";", "const MP4_HOLD = \"MP4_OK\";")
        self.assertIn("HONESTY", self.codes(f))
        f = S._js(self.files, "const NATIVE_REVIEW = \"NEEDS_NATIVE_REVIEW\";", "const NATIVE_REVIEW = \"OK\";")
        self.assertIn("HONESTY", self.codes(f))
        self.assertIn("HONESTY", self.codes(self.html("<p>Translation reviewed by a volunteer.</p>\n")))
        self.assertIn("HONESTY", self.codes(self.html("<p>The narrated video is ready.</p>\n")))

    def test_manifest_honesty_tamper(self):
        man = S.STUDIO + "/" + S.MANIFEST
        for old, new in ((b"MP4_HOLD_PENDING_KOKORO", b"MP4_READY_FOR_JUDGES"),
                         (b"NEEDS_NATIVE_REVIEW", b"NATIVE_REVIEW_DONE"), (b"academic", b"commercial")):
            with self.subTest(new=new):
                f = S._set(self.files, man, self.files[man].replace(old, new))
                self.assertIn("MANIFEST_MISMATCH", self.codes(f))

    def test_manifest_key_order_must_be_canonical(self):
        man = S.STUDIO + "/" + S.MANIFEST
        obj = S.json.loads(self.files[man])
        compact = (S.json.dumps(obj, sort_keys=True) + "\n").encode("ascii")
        self.assertIn("MANIFEST_MISMATCH", self.codes(S._set(self.files, man, compact)))

    def test_frozen_drift_each_pin(self):
        for rel in sorted(S.FROZEN):
            with self.subTest(rel=rel):
                f = S._set(self.files, rel, self.files[rel] + b"\n")
                self.assertIn("FROZEN_DRIFT", self.codes(f))

    def test_hygiene(self):
        self.assertEqual(S.hygiene("x", b"ok\n"), [])
        for bad in (b"no-lf", b"two\n\n", b"cr\r\n", b"tab\t\n", b"nul\x00\n", b"bell\x07\n", b"x" * 121 + b"\n",
                    "caf\u00e9\n".encode("utf-8")):
            with self.subTest(bad=bad[:12]):
                self.assertEqual(S.codes(S.hygiene("x", bad)), ["HYGIENE"])

    def test_train_id_leak_case_insensitive(self):
        ids = S.build_ids([syn_rescuer(3)], [syn_pet(5)])
        self.assertEqual(self.codes(self.files, ids), [])
        for leak in (syn_pet(5), syn_pet(5).upper(), syn_rescuer(3).upper()):
            with self.subTest(leak=leak[:4]):
                f = self.js("    const k = \"" + leak + "\";\n")
                self.assertIn("TRAIN_ID_LEAK", self.codes(f, ids))

    def test_api_refusals(self):
        with self.assertRaises(S.Refusal):
            S.verify_files([], None)
        with self.assertRaises(S.Refusal):
            S.verify_files({"a": "str"}, None)
        with self.assertRaises(S.Refusal):
            S.verify_files(self.files, {"by_len": {}, "pf": (0, frozenset()), "n": -1, "x": 1})
        with self.assertRaises(S.Refusal):
            S.id_hits(b"x", S.build_ids(["a"], ["b"]))
        with self.assertRaises(S.Refusal):
            S.build_ids(["a", ""], ["b"])
        bad = S.build_ids(["a"], ["b"])
        bad["pf"] = (5, bad["pf"][1])
        self.assertFalse(S.ids_ok(bad))


class DiskTests(TmpCase):
    def test_copy_is_go(self):
        rc, rep, err = self.verify()
        self.assertEqual((rc, rep["status"], err), (0, "SHARE_STUDIO_GO", ""))

    def test_symlinked_studio_file(self):
        js = self.t.path(S.STUDIO + "/share_studio.js")
        real = os.path.join(self.t.root, "real.js")
        os.rename(js, real)
        os.symlink(real, js)
        rc, rep, _ = self.verify()
        self.assertEqual(rc, 1)
        self.assertIn("FILE_UNSAFE", rep["codes"])

    def test_hardlinked_studio_file(self):
        os.link(self.t.path(S.STUDIO + "/app.css"), os.path.join(self.t.root, "alias.css"))
        rc, rep, _ = self.verify()
        self.assertEqual(rc, 1)
        self.assertIn("FILE_UNSAFE", rep["codes"])

    def test_extra_and_missing_studio_files(self):
        self.t.write(S.STUDIO + "/extra.js", b"x\n")
        rc, rep, _ = self.verify()
        self.assertIn("STUDIO_LISTING", rep["codes"])
        os.remove(self.t.path(S.STUDIO + "/extra.js"))
        os.remove(self.t.path(S.STUDIO + "/app.css"))
        rc, rep, _ = self.verify()
        self.assertEqual(rc, 1)
        self.assertIn("STUDIO_LISTING", rep["codes"])

    def test_oversize_js_on_disk(self):
        self.t.write(S.STUDIO + "/share_studio.js", b"/" * 70000 + b"\n")
        rc, rep, _ = self.verify()
        self.assertEqual(rc, 1)
        self.assertIn("FILE_OVERSIZE", rep["codes"])

    def test_disk_xss_cdn_after_reseal(self):
        rel = S.STUDIO + "/share_studio.js"
        b = self.t.read(rel).replace(S.ANCHOR_JS.encode(), S.ANCHOR_JS.encode() + b"    svg.innerHTML = s;\n", 1)
        self.t.write(rel, b)
        self.t.reseal()
        rc, rep, _ = self.verify()
        self.assertEqual((rc, rep["codes"]), (1, ["XSS_SINK"]))
        rel = S.STUDIO + "/index.html"
        b = self.t.read(rel).replace(b"<main", b"<script src=\"https://cdn.example.net/x.js\"></script>\n<main", 1)
        self.t.write(rel, b)
        self.t.reseal()
        rc, rep, _ = self.verify()
        self.assertIn("EXTERNAL_URL", rep["codes"])
        self.assertIn("HTML_STRUCTURE", rep["codes"])

    def test_frozen_v56_drift_on_disk(self):
        self.t.write("web/v56/MANIFEST.json", self.t.read("web/v56/MANIFEST.json").replace(b"academic", b"x"))
        rc, rep, _ = self.verify()
        self.assertEqual((rc, rep["codes"]), (1, ["FROZEN_DRIFT"]))

    def test_synthetic_csv_leak_and_clean(self):
        csvp = self.t.csv()
        rc, rep, err = self.verify("--train-csv", csvp)
        self.assertEqual((rc, rep["train_ids_checked"], rep["train_id_hits"], err), (0, 20588, 0, ""))
        rel = S.STUDIO + "/index.html"
        self.t.write(rel, self.t.read(rel).replace(b"<main", ("<p>" + syn_pet(77).upper() + "</p>\n<main").encode(),
                                                   1))
        self.t.reseal()
        rc, rep, _ = self.verify("--train-csv", csvp)
        self.assertEqual((rc, rep["codes"], rep["train_id_hits"]), (1, ["TRAIN_ID_LEAK"], 1))

    def test_csv_wrong_counts_refused(self):
        csvp = self.t.csv(n_resc=5595, n_pets=14992)
        rc, rep, err = self.verify("--train-csv", csvp)
        self.assertEqual((rc, rep), (2, None))
        self.assertTrue(err.startswith("error: "))

    def test_csv_symlink_and_fifo_refused(self):
        csvp = self.t.csv()
        link = os.path.join(self.t.root, "link.csv")
        os.symlink(csvp, link)
        self.assertEqual(self.verify("--train-csv", link)[0], 2)
        fifo = os.path.join(self.t.root, "fifo.csv")
        os.mkfifo(fifo)
        self.assertEqual(self.verify("--train-csv", fifo)[0], 2)

    def test_comp_dir_symlink_and_wrong_case_refused(self):
        link = os.path.join(self.t.root, "link")
        os.symlink(self.t.comp, link)
        self.assertEqual(run(["verify", "--comp-dir", link])[0], 2)
        wrong = os.path.join(self.t.root, "COMP")
        if os.path.isdir(wrong):
            self.assertEqual(run(["verify", "--comp-dir", wrong])[0], 2)

    def test_wrong_case_studio_file(self):
        p = self.t.path(S.STUDIO + "/app.css")
        os.rename(p, self.t.path(S.STUDIO + "/App.css"))
        rc, rep, _ = self.verify()
        self.assertEqual(rc, 1)
        self.assertIn("STUDIO_LISTING", rep["codes"])

    def test_matrix_on_copy(self):
        rc, out, _ = run(["simulate-matrix", "--comp-dir", self.t.comp])
        self.assertEqual(rc, 0)
        self.assertEqual(S.json.loads(out)["failed"], 0)


class CliTests(unittest.TestCase):
    def test_refusals_rc2_empty_stdout(self):
        for argv in ([], ["--help"], ["verify", "-h"], ["nope"], ["verify", "--x", "1"], ["verify", "--comp-dir"],
                     ["verify", "--comp-dir", "a", "--comp-dir", "b"], ["verify", "--comp-dir", ""],
                     ["verify", "--comp-dir", "rel/path"], ["verify", "--comp-dir", "/private/tmp/../tmp"],
                     ["verify", "--comp-dir", COMP + "/"], ["verify", "--comp-dir", "/no/such/dir/i763"],
                     ["verify", "--train-csv", "/no/such/file.csv"], ["verify", "--comp-dir", "/x\u00e9"],
                     ["redos-bench", "--x", "1"], ["simulate-matrix", "--comp-dir", "//x"]):
            with self.subTest(argv=argv):
                rc, out, err = run(argv)
                self.assertEqual((rc, out), (2, ""))
                self.assertTrue(err.startswith("error: ") and err.endswith("\n") and err.count("\n") == 1)
                self.assertTrue(err.isascii())

    def test_non_list_argv(self):
        with self.assertRaises(S.Refusal):
            S.parse_args("verify")
        with self.assertRaises(S.Refusal):
            S.parse_args(["verify", 1])

    def test_no_module_side_effects(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            _load()
        self.assertEqual(buf.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
