"""Unit tests for scripts/v56_pages_preflight.py (PetFinder v5.6 unified Pages portal, Item 768). Stdlib only.

The verifier is loaded from its file as a private module. Gates run on the real tree, on in-memory mutations
(verify_files / simulate_matrix) and on disk copies under /private/tmp/i768_t.* that the tests remove: symlinks,
FIFOs, hard links, wrong case, extra files and refused command lines. Train IDs here are synthetic letters-only
strings with a 'qz' prefix (real IDs are hex), so no real ID appears. Nothing is printed on success.
"""

import importlib.util
import io
import os
import shutil
import tempfile
import unittest

COMP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(COMP, "scripts", "v56_pages_preflight.py")
TMP_BASE = "/private/tmp" if os.path.isdir("/private/tmp") else os.path.realpath(tempfile.gettempdir())


def _load():
    spec = importlib.util.spec_from_file_location("v56_pages_preflight_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = _load()


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    rc = P.run_cli(argv, out, err)
    return rc, out.getvalue(), err.getvalue()


def needed_rels():
    rels = set(P.FROZEN) | set(P.OWN)
    for d, names in P.SITE_DIRS.items():
        rels.update(d + "/" + n for n in names)
    return sorted(rels)


class TreeCase(unittest.TestCase):
    """Copies the published tree into a fresh temporary root for each test."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="i768_t.", dir=TMP_BASE)
        self.root = os.path.join(self.tmp, "comp")
        for rel in needed_rels():
            dst = os.path.join(self.root, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(os.path.join(COMP, rel), "rb") as src, open(dst, "wb") as f:
                f.write(src.read())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def p(self, rel):
        return os.path.join(self.root, rel)

    def codes(self):
        return P.verify_tree(self.root)["codes"]


class RealTreeTests(unittest.TestCase):
    def test_real_tree_go(self):
        rep = P.verify_tree(COMP)
        self.assertEqual(rep["status"], "PAGES_PREFLIGHT_GO", rep["findings"])
        self.assertEqual(rep["frozen_pins"], 15)
        self.assertEqual(rep["model_slice"], "bf84f90a4bc8")

    def test_cli_verify_deterministic(self):
        a = run(["verify", "--root", COMP])
        b = run(["verify", "--root", COMP])
        self.assertEqual(a[0], 0)
        self.assertEqual(a, b)
        self.assertEqual(a[2], "")

    def test_simulate_matrix_go(self):
        rep, rc = P.simulate_matrix(COMP)
        bad = [r for r in rep.get("rows", []) if not r["ok"]]
        self.assertEqual((rc, rep["status"]), (0, "MATRIX_GO"), bad)
        self.assertGreaterEqual(rep["scenarios"], 50)

    def test_redos_bench_ok(self):
        rep, rc = P.redos_bench()
        self.assertEqual(rc, 0, [r for r in rep["rows"] if r["ms"] > rep["limit_ms"]])

    def test_portal_manifest_canonical(self):
        files = {}
        for n in P.ASSETS:
            with open(os.path.join(COMP, P.PORTAL, n), "rb") as f:
                files[n] = f.read()
        with open(os.path.join(COMP, P.PORTAL, P.MANIFEST), "rb") as f:
            self.assertEqual(f.read(), P.manifest_bytes(files))

    def test_portal_has_no_script_and_labels(self):
        with open(os.path.join(COMP, P.PORTAL, "index.html"), "rb") as f:
            html = f.read().decode("ascii")
        self.assertNotIn("<script", html.lower())
        self.assertEqual(html.count(P.CSP_LINE), 1)
        for lab in (P.MP4_HOLD, P.NATIVE_REVIEW, "v5.2.2", P.DEMO_SHA12):
            self.assertIn(lab, html)


class UnitTests(unittest.TestCase):
    def test_phone_like(self):
        self.assertTrue(P.phone_like("call +60 12" "-345 6789 now"))
        self.assertTrue(P.phone_like("x 01234" "56789 y"))
        self.assertFalse(P.phone_like("mp4 8e29b8774057 and bf84f90a4bc8"))
        self.assertFalse(P.phone_like("6,690,166 B and 20,588 IDs on 2026-12-30"))
        self.assertFalse(P.phone_like("1234--5678--9012"))
        self.assertFalse(P.phone_like(""))
        self.assertTrue(P.phone_like("\xe9 01234" "56789"))

    def test_at_sign_any_encoding(self):
        for t in ("a" + P.AT_SIGN + "b", "a&" "#64;b", "a&" "#x40;b", "a%" "40b"):
            self.assertEqual(P.codes(P.scan_common("x", t, False)), ["PII"], t)

    def test_commercial_handle_compacted(self):
        h = P.COMMERCIAL_HANDLES[0]
        t = " ".join(h[:3]) + "." + h[3:].upper()
        self.assertEqual(P.codes(P.scan_common("x", t, False)), ["IDENTITY_LEAK"])

    def test_strict_json(self):
        with self.assertRaises(ValueError):
            P.strict_json(b'{"a": 1, "a": 2}')
        with self.assertRaises(ValueError):
            P.strict_json(b'{"a": NaN}')
        with self.assertRaises(ValueError):
            P.strict_json(b"[" * 70)

    def test_html_whitelist(self):
        base = P.DOCTYPE + P.CSP_LINE + "\n"
        links = "".join('<a href="%s">x</a>' % h for h in P.HREFS)
        self.assertEqual(P.scan_html(base + links + "\n"), [])
        self.assertIn("HTML_HANDLER", P.codes(P.scan_html(base + links + '<p onmouseover="x">')))
        self.assertIn("HTML_TAG", P.codes(P.scan_html(base + links + "<svg>")))
        self.assertIn("HTML_SYNTAX", P.codes(P.scan_html(base + links + "<p class='x'>")))
        self.assertIn("HTML_SYNTAX", P.codes(P.scan_html(base + links + "<p <a>")))

    def test_honesty_backing(self):
        card = "v5.2.2 8e29b8774057 172.5 s Kokoro-82M"
        good = ("MP4_HOLD_PENDING_KOKORO NEEDS_NATIVE_REVIEW v5.2.2 <code>8e29b8774057</code> 172.5 s Kokoro-82M "
                "docs/v521_launch_card.md <code>bf84f90a4bc8</code>")
        self.assertEqual(P.honesty(good, card), [])
        self.assertEqual(P.codes(P.honesty(good.replace("<code>bf84", "<code>af84"), card)), ["HONESTY"])
        self.assertEqual(P.codes(P.honesty(good, card.replace("172.5", "170.0"))), ["HONESTY"])

    def test_train_ids(self):
        ids = P.build_ids([P.SYN_IDS[1]], [P.SYN_IDS[0]])
        self.assertEqual(P.id_hits("a " + P.SYN_IDS[0].upper() + " b", ids), 1)
        self.assertEqual(P.id_hits("qzppppppx", ids), 0)
        with self.assertRaises(P.Refusal):
            P.id_hits("x", {"n": 1})

    def test_verify_files_rejects_bad_input(self):
        with self.assertRaises(P.Refusal):
            P.verify_files({"a": "str"})
        with self.assertRaises(P.Refusal):
            P.verify_files({}, ids={"bad": 1})


class CliTests(unittest.TestCase):
    def assertRefused(self, argv):
        rc, out, err = run(argv)
        self.assertEqual(rc, 2, argv)
        self.assertEqual(out, "", argv)
        self.assertTrue(err.startswith("error: ") and err.endswith("\n") and err.count("\n") == 1, err)

    def test_refusals(self):
        for argv in ([], ["nope"], ["verify", "--help"], ["-h"], ["verify", "--root"],
                     ["verify", "--root", "rel/path"], ["verify", "--root", "/a/../b"], ["verify", "--root", "/a//b"],
                     ["verify", "--root", "/a/"], ["verify", "--root", ""], ["verify", "--bogus", "x"],
                     ["verify", "--root", COMP, "--root", COMP], ["redos-bench", "--root", COMP],
                     ["simulate-matrix", "--train-csv", "/x"], ["verify", "--root", "/\x01x"],
                     ["verify", "--root", COMP + "/does-not-exist"],
                     ["verify", "--root", COMP, "--train-csv", COMP + "/missing.csv"]):
            self.assertRefused(argv)

    def test_non_string_args(self):
        self.assertEqual(run([1])[0], 2)


class FsTests(TreeCase):
    def test_copy_is_go(self):
        self.assertEqual(self.codes(), [])

    def test_symlinked_portal_file(self):
        target = self.p(P.PORTAL + "/app.css")
        os.rename(target, target + ".real")
        os.symlink(target + ".real", target)
        self.assertEqual(self.codes(), ["FILE_UNSAFE", "SITE_LISTING"])

    def test_symlinked_root_refused(self):
        link = os.path.join(self.tmp, "link")
        os.symlink(self.root, link)
        rc, out, err = run(["verify", "--root", link])
        self.assertEqual((rc, out), (2, ""))

    def test_fifo_does_not_hang(self):
        target = self.p(P.PORTAL + "/index.html")
        os.remove(target)
        os.mkfifo(target)
        self.assertIn("FILE_UNSAFE", self.codes())

    def test_hard_link(self):
        target = self.p(P.PORTAL + "/app.css")
        os.link(target, os.path.join(self.tmp, "hard"))
        self.assertIn("FILE_UNSAFE", self.codes())

    def test_wrong_case_directory(self):
        os.rename(self.p(P.PORTAL), self.p("web/V56_portal"))
        self.assertIn("SITE_LISTING", self.codes())

    def test_wrong_case_file(self):
        os.rename(self.p("web/v56/index.html"), self.p("web/v56/INDEX.html"))
        got = self.codes()
        self.assertIn("SITE_LISTING", got)
        self.assertIn("LINK_TARGET", got)

    def test_extra_published_file(self):
        with open(self.p("web/v56_share_studio/notes.txt"), "wb") as f:
            f.write(b"x\n")
        self.assertEqual(self.codes(), ["SITE_LISTING"])

    def test_simulate_matrix_needs_clean_tree(self):
        os.remove(self.p(P.OWN[0]))
        rep, rc = P.simulate_matrix(self.root)
        self.assertEqual((rc, rep["status"]), (1, "MATRIX_HOLD"))

    def test_train_csv(self):
        csvp = os.path.join(self.tmp, "train.csv")
        with open(csvp, "w") as f:
            f.write("Type,RescuerID,PetID\n1,%s,%s\n" % (P.SYN_IDS[1], P.SYN_IDS[0]))
        ids = P.load_train_ids(csvp, (1, 1))
        self.assertEqual(ids["n"], 2)
        self.assertEqual(P.verify_tree(self.root, ids)["status"], "PAGES_PREFLIGHT_GO")
        with open(self.p(P.OWN[0]), "ab") as f:
            f.write(P.SYN_IDS[0].encode("ascii") + b"\n")
        rep = P.verify_tree(self.root, ids)
        self.assertEqual(rep["codes"], ["TRAIN_ID_LEAK"])
        self.assertEqual(rep["train_id_hits"], 1)
        with self.assertRaises(P.Refusal):
            P.load_train_ids(csvp)
        fifo = os.path.join(self.tmp, "fifo.csv")
        os.mkfifo(fifo)
        with self.assertRaises(P.Refusal):
            P.load_train_ids(fifo, (1, 1))


if __name__ == "__main__":
    unittest.main()
