"""Tests for scripts/v56_photo_enhancer.py (Item 786; stdlib unittest, offline, nothing printed to stdout).

Temporary trees live under tempfile.gettempdir() with the prefix i786- and are removed by addCleanup.
"""

import ast
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import v56_photo_enhancer as pe  # noqa: E402

AT = chr(ord("A") - 1)
AMP = "&" + "#"
BS = "\\"
STDLIB = {"csv", "gc", "hashlib", "io", "itertools", "json", "os", "stat", "sys", "time"}


def cli(argv):
    out, err = io.StringIO(), io.StringIO()
    rc = pe.run_cli(argv, out, err)
    return rc, out.getvalue(), err.getvalue()


def make_tree(test):
    """Copy every file the verifier reads into a fresh temp competition dir."""
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="i786-"))
    test.addCleanup(shutil.rmtree, tmp, True)
    rels = list(pe.OWN) + sorted(pe.FROZEN_FILES)
    for d in pe.FROZEN_TREES:
        rels.extend(d + "/" + n for n in sorted(os.listdir(os.path.join(ROOT, d))))
    for rel in rels:
        dst = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(os.path.join(ROOT, rel), "rb") as src, open(dst, "wb") as fh:
            fh.write(src.read())
    return tmp


def write_csv(test, rows):
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="i786-"))
    test.addCleanup(shutil.rmtree, tmp, True)
    p = os.path.join(tmp, "train.csv")
    with open(p, "w", encoding="utf-8", newline="") as fh:
        fh.write("Name,RescuerID,PetID\n")
        for r in rows:
            fh.write(",".join(r) + "\n")
    return p


class SourceTests(unittest.TestCase):
    def test_py39_ast_and_stdlib_only(self):
        for rel in ("scripts/v56_photo_enhancer.py", "tests/test_v56_photo_enhancer.py"):
            with open(os.path.join(ROOT, rel), "rb") as fh:
                tree = ast.parse(fh.read(), rel, feature_version=(3, 9))
            if rel.startswith("scripts/"):
                mods = set()
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        mods.update(a.name.split(".")[0] for a in node.names)
                    elif isinstance(node, ast.ImportFrom):
                        mods.add((node.module or "").split(".")[0])
                self.assertLessEqual(mods, STDLIB)
                names = set(n.id for n in ast.walk(tree) if isinstance(n, ast.Name))
                self.assertFalse(names & {"eval", "exec", "compile", "__import__"})

    def test_manifest_is_canonical(self):
        files = {}
        for n in pe.ASSETS:
            with open(os.path.join(ROOT, pe.APP, n), "rb") as fh:
                files[n] = fh.read()
        with open(os.path.join(ROOT, pe.APP, pe.MANIFEST), "rb") as fh:
            man = fh.read()
        self.assertEqual(man, pe.manifest_bytes(files))
        obj = pe.strict_json(man)
        self.assertIs(obj["zero_upload"], True)
        self.assertIs(obj["offline_only"], True)
        self.assertEqual(obj["baseline_only_video"], "v5.2.2")
        self.assertEqual(list(obj), sorted(obj))


class VerifyTests(unittest.TestCase):
    def test_real_tree_go_and_deterministic(self):
        a = pe.verify_tree(ROOT)
        b = pe.verify_tree(ROOT)
        self.assertEqual(a["status"], pe.GO, a["findings"])
        self.assertEqual(pe.dumps(a), pe.dumps(b))
        self.assertEqual(a["frozen_trees"]["web/v56"], "6d8d897e6ca9")
        self.assertEqual(a["frozen_trees"]["web/v56_share_studio"], "768d2b05ed1b")
        self.assertEqual(a["frozen_trees"]["web/v56_portal"], "baaa0d23af05")

    def test_matrix_go(self):
        rep, rc = pe.simulate_matrix(ROOT)
        bad = [r for r in rep["rows"] if not r["ok"]]
        self.assertEqual(bad, [])
        self.assertEqual((rc, rep["status"]), (0, "MATRIX_GO"))
        self.assertGreaterEqual(rep["scenarios"], 50)

    def test_static_scans_clean(self):
        with open(os.path.join(ROOT, pe.APP, "enhancer.js"), encoding="ascii") as fh:
            js = fh.read()
        self.assertEqual(pe.scan_js(js), [])
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "eval", "fetch", "XMLHttpRequest",
                     "WebSocket", "sendBeacon", "Function"):
            self.assertNotIn(sink, pe.js_identifiers(js))
        self.assertNotIn(AT, js)


class StrictJsonTests(unittest.TestCase):
    def test_refusals(self):
        bad = [b'{"a": 1, "a": 2}', b'{"a": NaN}', b'{"a": Infinity}', b'{"a": -Infinity}', b'{"a": 1e309}',
               b'{"a": 1.5}', b'[[[[[1]]]]]', b'{"a": 1234567890123}', '{"a": "\u00e9"}'.encode("utf-8"),
               b" " * (pe.CAPS[pe.MANIFEST] + 1), b"[" * 3 + b"1" + b"]" * 3 + b"x", b'{"a":' * 30]
        for data in bad:
            with self.assertRaises((ValueError, UnicodeDecodeError), msg=data[:20]):
                pe.strict_json(data)
        with self.assertRaises(ValueError):
            pe.strict_json("{}")

    def test_accepts_plain(self):
        self.assertEqual(pe.strict_json(b'{"a": [1, true, null, "x"]}'), {"a": [1, True, None, "x"]})


class AtSignTests(unittest.TestCase):
    def test_forms_detected(self):
        forms = [AT, AMP + "64;", AMP + "064", AMP + "0000064;", AMP + "x40;", AMP + "X0040;", AMP + "x40",
                 "%" + "40", "%" + "2540", BS + "x40", BS + "u0040", BS + "u{40}", BS + "u{0040}", BS + "100",
                 BS + "40 ", BS + "000040", "&" + "commat;", "&" + "Commat", "[" + "at]", "(" + "AT)", "{" + "at}",
                 chr(0xFF20), chr(0xFE6B)]
        for f in forms:
            self.assertTrue(pe.at_sign_hits("x " + f + " y"), msg=repr(f))

    def test_near_misses_clean(self):
        for t in (AMP + "640;", AMP + "6400", AMP + "x400;", AMP + "x40a", "4 0", "at", "the cat sat",
                  BS + "40a", "100%", "x40"):
            self.assertEqual(pe.at_sign_hits(t), [], msg=t)

    def test_type(self):
        with self.assertRaises(pe.Refusal):
            pe.at_sign_hits(b"x")


class CommercialTests(unittest.TestCase):
    def test_words_and_handles(self):
        for w in ("rrevif", "ecirp", "gniri" + "h", "eciovni", "yub"):
            self.assertTrue(pe.commercial_hits("a " + w[::-1].upper() + " b"), msg=w)
        self.assertTrue(pe.commercial_hits("uh-oul-ux"[::-1]))
        self.assertTrue(pe.commercial_hits("r.r.e.v.i.f"[::-1]))

    def test_clean_words(self):
        self.assertEqual(pe.commercial_hits("contrast border reorder client-side adoption shelter"), [])


class IdTests(unittest.TestCase):
    def setUp(self):
        self.ids = pe.build_ids(["ab" + "c" * 30], ["ab" + "d" * 7])

    def test_hits(self):
        self.assertEqual(pe.id_hits("x " + "AB" + "D" * 7 + " y", self.ids), 1)
        self.assertEqual(pe.id_hits("x " + "ab" + "c" * 30 + "ab" + "d" * 7, self.ids), 2)
        self.assertEqual(pe.id_hits("nothing here", self.ids), 0)

    def test_flood_fails_closed(self):
        self.assertEqual(pe.id_hits(("ab" + "d" * 7 + " ") * 1100, self.ids), pe.MAX_ID_CANDIDATES + 1)

    def test_refusals(self):
        with self.assertRaises(pe.Refusal):
            pe.id_hits("x" * (pe.OWN_CAP + 1), self.ids)
        with self.assertRaises(pe.Refusal):
            pe.id_hits("x", {"by_len": {}, "pf": (0, frozenset()), "n": True})
        with self.assertRaises(pe.Refusal):
            pe.build_ids(["x" * 65], [])

    def test_load_train_ids(self):
        p = write_csv(self, [("a", "r1", "p1"), ("b", "r1", "p2")])
        ids = pe.load_train_ids(p, counts=(1, 2), pin=None)
        self.assertEqual(ids["n"], 3)
        with self.assertRaises(pe.Refusal):
            pe.load_train_ids(p, counts=(1, 2))
        with self.assertRaises(pe.Refusal):
            pe.load_train_ids(p, counts=(2, 2), pin=None)
        short = write_csv(self, [("a", "r1")])
        with self.assertRaises(pe.Refusal):
            pe.load_train_ids(short, counts=(1, 1), pin=None)


class FsTests(unittest.TestCase):
    def test_temp_copy_go(self):
        tmp = make_tree(self)
        self.assertEqual(pe.verify_tree(tmp)["status"], pe.GO)

    def test_symlink_member(self):
        tmp = make_tree(self)
        p = os.path.join(tmp, pe.APP, "app.css")
        os.rename(p, p + ".real")
        os.symlink(p + ".real", p)
        got = pe.codes(pe.verify_tree(tmp)["findings"])
        self.assertIn("FILE_UNSAFE", got)
        self.assertIn("SITE_LISTING", got)

    def test_fifo_member_does_not_block(self):
        tmp = make_tree(self)
        p = os.path.join(tmp, "docs", "v56_photo_enhancer.md")
        os.remove(p)
        os.mkfifo(p)
        self.assertIn("FILE_UNSAFE", pe.codes(pe.verify_tree(tmp)["findings"]))

    def test_hard_link_and_extra_file(self):
        tmp = make_tree(self)
        p = os.path.join(tmp, pe.APP, "index.html")
        os.link(p, os.path.join(tmp, "spare.html"))
        with open(os.path.join(tmp, pe.APP, "notes.txt"), "w") as fh:
            fh.write("x\n")
        got = pe.codes(pe.verify_tree(tmp)["findings"])
        self.assertIn("FILE_UNSAFE", got)
        self.assertIn("SITE_LISTING", got)

    def test_frozen_tree_touch(self):
        tmp = make_tree(self)
        with open(os.path.join(tmp, "web", "v52", "extra.js"), "w") as fh:
            fh.write("x\n")
        self.assertEqual(pe.codes(pe.verify_tree(tmp)["findings"]), ["FROZEN_TREE"])

    def test_symlinked_root_refused(self):
        tmp = make_tree(self)
        link = tmp + "-link"
        os.symlink(tmp, link)
        self.addCleanup(os.remove, link)
        with self.assertRaises(pe.Refusal):
            pe.verify_tree(link)

    def test_write_out_once(self):
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="i786-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        p = os.path.join(tmp, "r.json")
        pe.write_out(p, ROOT, "{}\n")
        with open(p, "rb") as fh:
            self.assertEqual(fh.read(), b"{}\n")
        with self.assertRaises(pe.Refusal):
            pe.write_out(p, ROOT, "{}\n")
        with self.assertRaises(pe.Refusal):
            pe.write_out(ROOT + "/r.json", ROOT, "{}\n")


class CliTests(unittest.TestCase):
    def assertRefused(self, argv):
        rc, out, err = cli(argv)
        self.assertEqual((rc, out), (2, ""), msg=argv)
        self.assertEqual(err.count("\n"), 1, msg=argv)
        self.assertTrue(err.isascii() and err.startswith("error: "), msg=argv)

    def test_refusals(self):
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="i786-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        fifo = os.path.join(tmp, "fifo.csv")
        os.mkfifo(fifo)
        link = os.path.join(tmp, "link.csv")
        os.symlink(fifo, link)
        exists = os.path.join(tmp, "exists.json")
        with open(exists, "w") as fh:
            fh.write("{}\n")
        csvp = write_csv(self, [("a", "r1", "p1")])
        cases = [
            [], ["nope"], ["verify", "--help"], ["redos-bench", "-h"], ["verify", "--root"],
            ["verify", "--bogus", "x"], ["verify", "--root", ROOT, "--root", ROOT], ["verify", "--root", ""],
            ["verify", "--root", "rel/path"], ["verify", "--root", "/a/../b"], ["verify", "--root", "/a//b"],
            ["verify", "--root", "/nonexistent-i786-dir"], ["verify", "--root", "/tmp/caf" + chr(0xE9)],
            ["verify", "--train-csv", fifo], ["verify", "--train-csv", link], ["verify", "--train-csv", csvp],
            ["verify", "--train-csv", tmp + "/missing.csv"], ["verify", "--out", exists],
            ["verify", "--out", ROOT + "/report.json"], ["verify", "--out", "relative.json"],
            ["simulate-matrix", "--train-csv", csvp], ["redos-bench", "--root", ROOT],
        ]
        for argv in cases:
            self.assertRefused(argv)
        self.assertGreaterEqual(len(cases), 10)
        self.assertFalse(os.path.exists(ROOT + "/report.json"))

    def test_verify_go_and_out(self):
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="i786-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        rc, out, err = cli(["verify", "--root", ROOT, "--out", tmp + "/v.json"])
        self.assertEqual((rc, err), (0, ""))
        with open(tmp + "/v.json", encoding="ascii") as fh:
            self.assertEqual(fh.read(), out)
        self.assertEqual(json.loads(out)["status"], pe.GO)

    def test_redos_structure(self):
        rep, rc = pe.redos_bench(limit_ms=1000)
        self.assertEqual((rc, rep["status"]), (0, "REDOS_OK"))
        self.assertGreaterEqual(rep["probes"], 20)
        with self.assertRaises(pe.Refusal):
            pe.redos_bench(limit_ms=True)


if __name__ == "__main__":
    unittest.main()
