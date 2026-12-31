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
STDLIB = {"bisect", "csv", "gc", "hashlib", "io", "itertools", "json", "os", "stat", "sys", "time"}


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


class DagLayerTests(unittest.TestCase):
    """Item 801: this layer-2 verifier pins the layer-1 portal hub and nothing downstream (acyclic pin graph)."""

    DOWNSTREAM = ("scripts/v56_pages_preflight.py", "scripts/v56_pages_release_reconcile.py")

    def test_portal_tree_repinned_to_three_link_hub(self):
        self.assertEqual(
            pe.FROZEN_TREES["web/v56_portal"],
            "2d8837965257aeb2233d900598876a2e9cfa0848",  # PR1 (Item 989)
        )
        with open(os.path.join(ROOT, "web/v56_portal/index.html"), "rb") as fh:
            html = fh.read().decode("ascii")
        self.assertEqual(html.count('<a href="../v56_photo_enhancer/index.html">'), 1)
        self.assertIn("links every offline AI Fur Good page", html)  # PR1 (Item 989, P3)

    def test_no_downstream_pins(self):
        for rel in self.DOWNSTREAM:
            self.assertNotIn(rel, pe.FROZEN_FILES)
        self.assertEqual(len(pe.FROZEN_FILES), 11)
        self.assertNotIn("v56_pages_", "".join(sorted(pe.FROZEN_FILES)))

    def test_tree_without_downstream_scripts_is_go(self):
        tmp = make_tree(self)
        for rel in self.DOWNSTREAM:
            self.assertFalse(os.path.exists(os.path.join(tmp, rel)))
        self.assertEqual(pe.verify_tree(tmp)["status"], pe.GO)


class VerifyTests(unittest.TestCase):
    def test_real_tree_go_and_deterministic(self):
        a = pe.verify_tree(ROOT)
        b = pe.verify_tree(ROOT)
        self.assertEqual(a["status"], pe.GO, a["findings"])
        self.assertEqual(pe.dumps(a), pe.dumps(b))
        self.assertEqual(a["frozen_trees"]["web/v56"], "6d8d897e6ca9")
        self.assertEqual(a["frozen_trees"]["web/v56_share_studio"], "768d2b05ed1b")
        self.assertEqual(a["frozen_trees"]["web/v56_portal"], "2d8837965257")  # PR1 (Item 989)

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


CSP_META = '<meta http-equiv="Content-Security-Policy"\ncontent="' + pe.CSP + '">\n'
PORTAL = {"web/v56_portal/index.html"}


def base_tree():
    fs, files, trees = pe.read_tree(ROOT)
    assert fs == [], fs
    return dict(files), dict(trees)


def page():
    with open(os.path.join(ROOT, pe.APP, "index.html"), encoding="ascii") as fh:
        return fh.read()


def script():
    with open(os.path.join(ROOT, pe.APP, "enhancer.js"), encoding="ascii") as fh:
        return fh.read()


def move_csp(text, anchor, before=False):
    assert text.count(CSP_META) == 1 and anchor in text
    text = text.replace(CSP_META, "", 1)
    return text.replace(anchor, CSP_META + anchor if before else anchor + CSP_META, 1)


def page_codes(text):
    """Codes from verify_files after swapping in a new index.html (MANIFEST resealed)."""
    files, trees = base_tree()
    files[pe.APP + "/index.html"] = text.encode("ascii")
    pe._reseal(files)
    return pe.codes(pe.verify_files(files, trees))


def js_codes(text):
    files, trees = base_tree()
    files[pe.APP + "/enhancer.js"] = text.encode("ascii")
    pe._reseal(files)
    return pe.codes(pe.verify_files(files, trees))


def js_insert(snippet):
    anchor = "  setValues(DEFAULTS);\n"
    js = script()
    assert anchor in js
    return js.replace(anchor, "  " + snippet + "\n" + anchor, 1)


class Delta1Tests(unittest.TestCase):
    """Item 786 R0 I-1..I-3 and N-1..N-2 repros: every method fails on the parent e691cca92f08."""

    # I-1: CSP meta placement and head/body structure
    def test_i1_csp_in_body(self):
        self.assertEqual(page_codes(move_csp(page(), "<body>\n")), ["HTML_HEAD"])

    def test_i1_csp_in_noscript(self):
        self.assertEqual(page_codes(move_csp(page(), "<noscript>")), ["HTML_HEAD"])

    def test_i1_csp_in_title(self):
        self.assertEqual(page_codes(move_csp(page(), "<title>")), ["HTML_CSP", "HTML_HEAD"])

    def test_i1_csp_after_script(self):
        self.assertEqual(page_codes(move_csp(page(), "</head>\n", before=True)), ["HTML_HEAD"])

    def test_i1_head_body_structure(self):
        t = page()
        for bad in (t.replace("<body>\n", "<body>\n<head></head>\n", 1),
                    t.replace("<head>\n", "<body></body>\n<head>\n", 1),
                    t.replace("[simulated]</title>", "[simulated] <p></p></title>", 1),
                    t.replace("</head>\n<body>\n", "<body>\n", 1).replace("</body>\n", "</body>\n</head>\n", 1)):
            self.assertIn("HTML_HEAD", page_codes(bad))

    # I-2: strict_json depth masking and cap type
    def test_i2_string_brackets_depth7(self):
        with self.assertRaises(ValueError):
            pe.strict_json(b'{"a":"}}}}}}","b":[[[[[[1]]]]]]}')

    def test_i2_string_brackets_depth51(self):
        data = b'{"a":"' + b"}" * 55 + b'","b":' + b"[" * 50 + b"1" + b"]" * 50 + b"}"
        with self.assertRaises(ValueError):
            pe.strict_json(data, cap=pe.OWN_CAP)

    def test_i2_masked_depth_and_escapes(self):
        for data in (b'[[["]]]",[[[[1]]]],"[[["]]]', b'["' + b"\\" + b'"]]]]",[[[[[1]]]]]]', b'["x'):
            with self.assertRaises(ValueError, msg=data):
                pe.strict_json(data)
        self.assertEqual(pe.strict_json(b'{"a": "]]}}", "b": [[1]]}'), {"a": "]]}}", "b": [[1]]})

    def test_i2_cap_type(self):
        for cap in (True, 0, -1, 1.5, pe.OWN_CAP + 1, "4096"):
            with self.assertRaises(ValueError, msg=repr(cap)):
                pe.strict_json(b"1", cap=cap)
        self.assertEqual(pe.strict_json(b"1", cap=1), 1)

    # I-3: scan_js sinks, comments and computed string keys
    def test_i3_default_view_computed_fetch(self):
        self.assertEqual(js_codes(js_insert('document.defaultView["fe" + "tch"]("/steal");')), ["JS_SINK"])

    def test_i3_computed_inner_html(self):
        self.assertEqual(js_codes(js_insert('ui.note["inner" + "HTML"] = "x";')), ["JS_SINK"])
        self.assertEqual(js_codes(js_insert("ui.note ?. [ 'inner' + 'HTML' ] = 1;")), ["JS_SINK"])

    def test_i3_set_html_unsafe(self):
        self.assertEqual(js_codes(js_insert('ui.note.setHTMLUnsafe("x");')), ["JS_SINK"])

    def test_i3_crypto(self):
        self.assertEqual(js_codes(js_insert("crypto.getRandomValues(new Uint32Array(1));")), ["JS_SINK"])

    def test_i3_broadcast_channel(self):
        self.assertEqual(js_codes(js_insert('new BroadcastChannel("x");')), ["JS_SINK"])

    def test_i3_required_only_in_comment(self):
        js = "/*\n" + "\n".join(pe.JS_REQUIRED) + "\n*/\n" + '"use strict";\nui.go();\n'
        self.assertEqual(js_codes(js), ["JS_FEATURE"])
        js2 = "/*\n" + '"use strict";' + "\n*/\n" + script()[script().index("(function"):]
        self.assertIn("JS_FEATURE", js_codes(js2))

    def test_i3_unclosed_comment(self):
        self.assertEqual(js_codes(js_insert("/* unclosed")), ["JS_FEATURE", "JS_PUNCT"])

    def test_i3_banned_names_and_frozen_js_clean(self):
        new = {"defaultView", "ownerDocument", "setHTMLUnsafe", "parseHTMLUnsafe", "crypto", "BroadcastChannel",
               "MessageChannel", "Request", "Response", "Headers", "FontFace", "Audio", "Navigation",
               "HTMLElement", "Element", "Node", "Document"}
        self.assertLessEqual(new, pe.JS_BANNED)
        js = script()
        self.assertEqual(pe.scan_js(js), [])
        self.assertFalse(pe.js_string_index(pe.js_code_view(js)))
        self.assertIsNone(pe.js_code_view("a /* b"))
        self.assertEqual(pe.js_code_view("a/* x */b// y\nc"), "a b \nc")

    # N-1: at-sign edge forms
    def test_n1_css_hex6(self):
        for f in (BS + "000040a", BS + "0000400", BS + "000040", BS + "040 "):
            self.assertTrue(pe.at_sign_hits("x " + f + " y"), msg=repr(f))
        for t in (BS + "40a", BS + "0040ab", BS + "000400", BS + "0000041"):
            self.assertEqual(pe.at_sign_hits(t), [], msg=t)

    def test_n1_unicode8_octal_spaced(self):
        for f in (BS + "U00000040", BS + "u00000040", BS + "0100", "[ " + "at ]", "( " + "AT )", "{ " + "at  }",
                  "[\n" + "at\n]"):
            self.assertTrue(pe.at_sign_hits("x " + f + " y"), msg=repr(f))
        for t in ("[ a ] t", "look at this", "(a) (t)"):
            self.assertEqual(pe.at_sign_hits(t), [], msg=t)

    # N-2: direct public API hygiene
    def test_n2_verify_files_api(self):
        files, trees = base_tree()
        with self.assertRaises(TypeError):
            pe.verify_files(files, trees, listing_ok=True)
        big = dict(files)
        big["docs/v56_photo_enhancer.md"] = b"x\n" * (pe.OWN_CAP // 2) + b"qz" + b"p" * 7 + b"\n"
        with self.assertRaises(pe.Refusal):
            pe.verify_files(big, trees, ids=pe.build_ids([pe.SYN_IDS[1]], [pe.SYN_IDS[0]]))
        with self.assertRaises(pe.Refusal):
            pe.verify_files([], trees)

    def test_n2_ids_ok(self):
        ids = pe.build_ids(["ab" + "c" * 30], ["ab" + "d" * 7])
        self.assertTrue(pe.ids_ok(ids))
        neg = dict(ids, n=-1)
        self.assertFalse(pe.ids_ok(neg))
        wide = {"by_len": dict((k, {"a" * k}) for k in range(1, pe.MAX_ID_LENGTHS + 2)),
                "pf": (1, frozenset({"a"})), "n": pe.MAX_ID_LENGTHS + 1}
        self.assertFalse(pe.ids_ok(wide))

    def test_n2_scan_html_a_src_and_cap(self):
        t = page().replace(' <a href="../v56_portal/index.html">', '\n<a src="x" href="../v56_portal/index.html">', 1)
        self.assertIn("HTML_ATTR", pe.codes(pe.scan_html(t, PORTAL)))
        got = pe.scan_html("<>" * 32768, PORTAL)
        self.assertEqual(pe.codes(got), ["HTML_TAG"])
        self.assertEqual(len(got), 1)
        self.assertEqual(pe.scan_html(page(), PORTAL), [])
        with self.assertRaises(pe.Refusal):
            pe.scan_html(page(), ["web/v56_portal/index.html"])

    def test_matrix_and_bench_cover_delta1(self):
        names = set(s[0] for s in pe.scenarios())
        for n in ("d1_csp_in_body", "d1_csp_in_noscript", "d1_csp_in_title", "d1_csp_after_script",
                  "d1_js_default_view", "d1_js_required_in_comment", "d1_manifest_string_brackets",
                  "d1_at_css_hex6", "d1_at_spaced", "d1_a_src"):
            self.assertIn(n, names)
        probes = set(p[0] for p in pe._probes())
        for n in ("d1_html_title_flood", "d1_html_over_cap", "d1_json_string_brackets", "d1_at_css_hex6_flood",
                  "d1_js_block_comment_flood", "d1_js_bracket_flood"):
            self.assertIn(n, probes)


def head_insert(snippet):
    t = page()
    assert t.count("<head>\n") == 1
    return t.replace("<head>\n", "<head>\n" + snippet, 1)


def gc_median_ms(fn):
    """Larger of the GC-on and GC-off median of 3 runs (each run the larger of wall and CPU time)."""
    worst = 0.0
    for off in (False, True):
        was = pe.gc.isenabled()
        if off:
            pe.gc.disable()
        try:
            worst = max(worst, pe._median(fn))
        finally:
            if was:
                pe.gc.enable()
    return worst


class Delta2Tests(unittest.TestCase):
    """Item 786 D1 blind re-review D1-I-1..D1-I-3 and D1-N-1..D1-N-2: every method fails on the parent 67a6990347cb."""

    SINK = ' = "<b>xss</b>";'

    # D1-I-1 (a): comment markers inside string or regex literals
    def test_d1i1_string_comment_smuggling(self):
        js = js_insert('const h1 = "/*"; ui.note["inner" + "HTML"]' + self.SINK + ' const h2 = "*/";')
        self.assertIsNone(pe.js_code_view(js))
        self.assertEqual(js_codes(js), ["JS_FEATURE", "JS_PUNCT"])

    def test_d1i1_regex_comment_smuggling(self):
        js = js_insert('const r1 = /[/*]/; ui.note["inner" + "HTML"]' + self.SINK + ' const h2 = "*/";')
        self.assertIsNone(pe.js_code_view(js))
        self.assertEqual(js_codes(js), ["JS_FEATURE", "JS_PUNCT"])

    def test_d1i1_line_comment_string_smuggling(self):
        js = js_insert('const u = "//"; ui.note["inner" + "HTML"]' + self.SINK)
        self.assertIsNone(pe.js_code_view(js))
        self.assertIn("JS_PUNCT", js_codes(js))
        for bad in ('a = "x\ny";', "a = 'x\"; b = \"y';", 'a = "x', "a /* it's */ b", "a // it's\nb",
                    'a = "x"; /* "*/', "a\0b"):
            self.assertIsNone(pe.js_code_view(bad), msg=repr(bad))
        self.assertEqual(pe.js_code_view('a = "x y"; /* c */ b = \'z\';'), 'a = "x y";   b = \'z\';')

    # D1-I-1 (b): computed index brackets that do not start with a quote
    def test_d1i1_expression_index(self):
        for key in ('("inner" + "HTML")', '(0, "inner" + "HTML")', '0 || "inner" + "HTML"',
                    '1 ? "inner" + "HTML" : "x"', '["inner" + "HTML"][0]', "/inner/.source + 'HTML'"):
            js = js_insert("ui.note[" + key + "]" + self.SINK)
            # Delta-3 (D2-I-1): a regex literal is now refused by js_code_view (JS_PUNCT) before the index check.
            want = ["JS_FEATURE", "JS_PUNCT"] if key.startswith("/") else ["JS_SINK"]
            self.assertEqual(js_codes(js), want, msg=key)
        for code in ('x[("k")]', "x.of['k']", 'f()[0 || "k"]', 'a[b[c]]["k"]', "a[", "a]", 'a [ "k" ]'):
            self.assertTrue(pe.js_string_index(code), msg=code)
        for code in ('return ["a", "b"];', 'x = ["a"][0];', "a[b[c]]", 'f(["a"])', "typeof [1]"):
            self.assertFalse(pe.js_string_index(code), msg=code)
        self.assertTrue(pe.js_string_index("a[i / 2]"))
        self.assertEqual(pe.scan_js(script()), [])

    # D1-I-2: non-head elements or text inside head before the CSP meta
    def test_d1i2_head_content(self):
        for snippet in ("<p></p>\n", "x\n", "<div></div>\n", "<noscript><p>x</p></noscript>\n"):
            self.assertIn("HTML_HEAD", page_codes(head_insert(snippet)), msg=snippet)
        self.assertEqual(pe.scan_html(page(), PORTAL), [])

    # D1-N-2: duplicate title / html, tags or text outside head and body
    def test_d1n2_document_shape(self):
        t = page()
        for bad in (t.replace("</title>\n", "</title>\n<title>second</title>\n", 1),
                    t + "<html><p>x</p></html>\n",
                    t.replace("</head>\n<body>\n", "</head>\n<p>outside</p>\n<body>\n", 1),
                    t + "<p>outside</p>\n",
                    t + "x\n",
                    t.replace("</head>\n<body>\n", "</head>\nx\n<body>\n", 1)):
            self.assertIn("HTML_HEAD", page_codes(bad))

    # D1-I-3: css-hex6 at-sign check is one substring test
    def test_d1i3_hex6_flood_and_forms(self):
        o = pe.OWN_CAP
        probes = set(p[0] for p in pe._probes())
        self.assertLessEqual({"d2_at_css_hex6_bs_start", "d2_at_css_hex6_bs_end"}, probes)
        for flood in (BS + "00040a" + BS * (o - 7), BS * (o - 7) + BS + "00040a"):
            self.assertEqual(len(flood), o)
            self.assertLessEqual(gc_median_ms(lambda: pe.at_sign_hits(flood)), 20.0)
        for f in (BS + "000040a", BS + "0000400"):
            self.assertIn("css-hex6", pe.at_sign_hits("x " + f + " y"), msg=f)
        for t in (BS + "00040a", BS + "0040ab"):
            self.assertEqual(pe.at_sign_hits(t), [], msg=t)
        for f in (BS + "40 ", BS + "040 ", BS + "0040 ", BS + "00040 "):
            self.assertTrue(pe.at_sign_hits("x" + f + "y"), msg=f)

    # D1-N-1: per-asset caps for direct callers
    def test_d1n1_asset_caps(self):
        for name, size in (("enhancer.js", 77674), ("app.css", 11315)):
            files, trees = base_tree()
            data = files[pe.APP + "/" + name]
            files[pe.APP + "/" + name] = data + b"\n" * (size - len(data))
            self.assertEqual(len(files[pe.APP + "/" + name]), size)
            pe._reseal(files)
            with self.assertRaises(pe.Refusal, msg=name):
                pe.verify_files(files, trees)
        self.assertEqual(pe.codes(pe.scan_js(script() + "\n" * pe.CAPS["enhancer.js"])), ["JS_PUNCT"])
        self.assertEqual(pe.codes(pe.scan_css("a{}\n" * pe.CAPS["app.css"])), ["CSS_FORBIDDEN"])

    def test_matrix_and_bench_cover_delta2(self):
        names = set(s[0] for s in pe.scenarios())
        for n in ("d2_js_string_comment", "d2_js_regex_comment", "d2_js_paren_index", "d2_js_ternary_index",
                  "d2_head_p", "d2_head_text", "d2_head_noscript", "d2_second_title", "d2_tag_before_body",
                  "d2_after_html"):
            self.assertIn(n, names)
        probes = set(p[0] for p in pe._probes())
        for n in ("d2_js_string_flood", "d2_js_quote_pairs", "d2_js_nested_index", "d2_js_comment_quote",
                  "d2_html_head_text", "d2_html_text_flood"):
            self.assertIn(n, probes)


class Delta3Tests(unittest.TestCase):
    """Item 786 D2 blind re-review D2-I-1..D2-I-3 and D2-N-1..D2-N-2: every method fails on the parent 3581cb4a73dd."""

    XSS = '"<b>xss</b>"'

    # D2-I-1 + D2-N-1: regex literals refused; '/' outside strings and comments is division only
    def test_d2i1_regex_literals_refused(self):
        repros = ("const xss = " + self.XSS + "; const r1 = /[/*]/; ui.note[/inner/.source + /HTML/.source] = xss;"
                  " const r2 = /[*/]/;",
                  "const r = /a[/*]/;",
                  'const r1 = /"/; const s = "a"; const r2 = /"/;',
                  'const R = /a/["con" + "structor"];',
                  "return /a/;")
        for snippet in repros:
            js = js_insert(snippet)
            self.assertIsNone(pe.js_code_view(js), msg=snippet)
            got = js_codes(js)
            self.assertIn("JS_PUNCT", got, msg=snippet)
        files, trees = base_tree()
        files[pe.APP + "/enhancer.js"] = js_insert(repros[0]).encode("ascii")
        pe._reseal(files)
        rep = pe.report(pe.verify_files(files, trees), files, trees, None)
        self.assertEqual(rep["status"], "PHOTO_ENHANCER_HOLD")

    def test_d2n1_division_rule(self):
        # Delta-4 (D3-I-1 / D3-I-2): a newline next to the slash, and of / await before it, are now refused.
        for code in ("a / b", "f(x) / 2", "a[0] / 2", "x1 /= 2", "$ / _", "100/4", "a /* c */ b", 'x = "a/b";',
                     "x = 'a/b' + y;"):
            self.assertIsNotNone(pe.js_code_view(code), msg=code)
        for code in ("/a/", "x = /a/", "f(/a/)", "[/a/]", "{ } / 2", "return /a/", "typeof /a/", "x + /a/",
                     "a / / b", '"a" / 2', "a ? /b/ : c", "!/a/", "x.return / 2", "in /a/", "case /a/:",
                     "void /a/", "delete /a/", "throw /a/", "else /a/", "do /a/", "new /a/", "instanceof /a/",
                     "a\n/\nb", "of / 2", "await / 2"):
            self.assertIsNone(pe.js_code_view(code), msg=code)
        self.assertEqual(pe.js_code_view("a /* c */ b"), "a   b")
        js = script()
        code = pe.js_code_view(js)
        self.assertIsNotNone(code)
        strip = pe._strip_comments(pe._JS_SENTINEL.join(js.replace("'", '"').split('"')[0::2]))
        # 37 division '/' in live code (the code view holds 41: 4 more sit inside "image/..." string literals).
        self.assertEqual(strip.count("/"), 37)
        self.assertEqual(code.count("/"), 41)
        self.assertEqual(pe.scan_js(js), [])

    # D2-I-2: of / await / yield are no longer keywords
    def test_d2i2_of_await_index(self):
        self.assertTrue(pe._JS_KEYWORDS.isdisjoint({"of", "await", "yield"}))
        for snippet in ("const of = ui.note; of[" + '"inner" + "HTML"] = ' + self.XSS + ";",
                        "const await = ui.note; await[" + '"inner" + "HTML"] = ' + self.XSS + ";",
                        "const g4 = function (of) { of[(" + '"inner" + "HTML")] = ' + self.XSS + "; }; g4(ui.note);",
                        "const of = ui.note; of /* c */ [" + '"inner" + "HTML"] = ' + self.XSS + ";"):
            code = pe.js_code_view(js_insert(snippet))
            self.assertTrue(pe.js_string_index(code), msg=snippet)
            self.assertEqual(js_codes(js_insert(snippet)), ["JS_SINK"], msg=snippet)
        self.assertFalse(pe.js_string_index("for (const r of [ui.bright, ui.contrast]) { r.x(); }"))
        self.assertIn("for (const r of [ui.bright,", script())

    # D2-I-3: computed object keys and brackets after '}', quotes and '/'
    def test_d2i3_computed_keys_and_bracket_prev(self):
        self.assertLessEqual(set("}/" + chr(34) + chr(39)), pe._BRACKET_PREV)
        sinks = ('Object.assign(ui.note, { ["inner" + "HTML"]: ' + self.XSS + " });",
                 'const o = { a: 1, ["inner" + "HTML"]: ' + self.XSS + " };",
                 "const o2 = { [k]: 1 };",
                 'const f = function () {}["con" + "structor"]("return 42"); f();',
                 'const C = {}["con" + "structor"];',
                 'const S = ""["con" + "structor"];',
                 'const K = class {}["con" + "structor"];')
        for snippet in sinks:
            self.assertTrue(pe.js_string_index(snippet), msg=snippet)
            self.assertIn("JS_SINK", js_codes(js_insert(snippet)), msg=snippet)
        self.assertTrue(pe.js_string_index('const R = /a/["con" + "structor"];'))
        for code in ("{ [k] : 1 }", "{ [k]\n:\n1 }", "a[0]:", "a ? b[0] : c"):
            self.assertTrue(pe.js_string_index(code), msg=code)
        for code in ("{ a: [1, 2] }", "x = [1]; y = 2;", "a[0] ? b : c"):
            self.assertFalse(pe.js_string_index(code), msg=code)
        code = pe.js_code_view(script())
        self.assertFalse(pe.js_string_index(code))
        self.assertNotIn(b"]:", code.encode("ascii").translate(None, pe._WS_BYTES))

    # D2-N-2: Object reflection helpers banned
    def test_d2n2_object_reflection_banned(self):
        names = ("assign", "defineProperty", "defineProperties", "getOwnPropertyDescriptor",
                 "getOwnPropertyDescriptors", "getPrototypeOf", "setPrototypeOf")
        self.assertLessEqual(set(names), pe.JS_BANNED)
        for name in names:
            self.assertEqual(js_codes(js_insert("Object." + name + "(ui.note, {});")), ["JS_SINK"], msg=name)
        self.assertIn("Object.keys(", script())
        self.assertEqual(pe.scan_js(script()), [])

    # Linear-time floods
    def test_d3_floods_linear(self):
        self.assertTrue(callable(getattr(pe, "_division_only", None)))
        j = pe.CAPS["enhancer.js"]
        floods = ("a/" * (j // 2), "()/" * (j // 3), "a /" * (j // 3), "a" + " " * (j - 2) + "/",
                  "=/a/" * (j // 4), "return /" * (j // 8), "of[0]" * (j // 5), "await[0]" * (j // 8),
                  "await/" * (j // 6), "[" * j, "a" + "[" * (j // 2 - 2) + "]" * (j // 2 - 2) + ":",
                  "a[0] :" * (j // 6), "}[0]" * (j // 4))
        for flood in floods:
            self.assertLessEqual(len(flood), j)
            self.assertLessEqual(gc_median_ms(lambda: pe.scan_js(flood)), 20.0, msg=flood[:12])
        for flood in ("a /" * (j // 3), "of /" * (j // 4)):
            self.assertLessEqual(gc_median_ms(lambda: pe._division_only(flood)), 20.0)
        self.assertLessEqual(gc_median_ms(lambda: pe.js_string_index("a[" * (j // 4) + "]" * (j // 4) + ":")), 20.0)

    def test_matrix_and_bench_cover_delta3(self):
        names = set(s[0] for s in pe.scenarios())
        for n in ("d3_js_regex_sandwich", "d3_js_regex_quote", "d3_js_of_index", "d3_js_await_index",
                  "d3_js_computed_key", "d3_js_function_ctor", "d3_js_object_assign"):
            self.assertIn(n, names)
        probes = set(p[0] for p in pe._probes())
        for n in ("d3_js_division_flood", "d3_js_of_index_flood", "d3_js_await_division_flood",
                  "d3_js_open_bracket_flood", "d3_js_nested_colon_flood", "d3_js_colon_bracket_flood"):
            self.assertIn(n, probes)


class Delta4Tests(unittest.TestCase):
    """Item 786 D3 blind re-review D3-I-1, D3-I-2 and D3-N-1: every method fails on the parent 88710c0af4cc."""

    MID = 'ui.note[/inner/.source + /HTML/.source] = xss;'
    PRE = 'const xss = "<b>xss</b>"; '

    def assert_hold(self, snippet):
        js = js_insert(self.PRE + snippet)
        self.assertIsNone(pe.js_code_view(js), msg=snippet)
        files, trees = base_tree()
        files[pe.APP + "/enhancer.js"] = js.encode("ascii")
        pe._reseal(files)
        findings = pe.verify_files(files, trees)
        self.assertIn("JS_PUNCT", pe.codes(findings), msg=snippet)
        self.assertEqual(pe.report(findings, files, trees, None)["status"], "PHOTO_ENHANCER_HOLD", msg=snippet)

    # D3-I-1: a ')' closing an if / while / for / with / switch / catch header, ASI after a newline
    def test_d3i1_header_paren_regex_refused(self):
        m = self.MID
        for snippet in ("if (1) /[/*]/; " + m + " if (1) /[*/]/;",
                        "if (1) /[/*]/; const zf = [].filter[/con/.source + /structor/.source](/return 42/.source);"
                        " zf(); if (1) /[*/]/;",
                        "while (0) /[/*]/; " + m + " while (0) /[*/]/;",
                        "for (;0;) /[/*]/; " + m + " for (;0;) /[*/]/;",
                        "do {} while (0)\n/[/*]/; " + m + " do {} while (0)\n/[/*]/;",
                        "do {} while (0)\n/[/*]/; " + m + " do {} while (0)\n/[*/]/;",
                        'if (1) /"a/; const zs = "b"; if (1) /"a/;',
                        'if (1) /"a/; const zs = "/* hidden */"; if (1) /"a/;'):
            self.assert_hold(snippet)

    # D3-I-2: await / yield / of / break / continue before a regex literal
    def test_d3i2_keyword_regex_refused(self):
        m = self.MID
        for snippet in ("async function zf() { await /[/*]/; " + m + " await /[*/]/; } zf();",
                        "if (0) for (const zx of /[/*]/); " + m + " if (0) for (const zx of /[*/]/);",
                        "function* zg() { yield /[/*]/; " + m + " yield /[*/]/; }",
                        "for (let zi = 0; zi < 1; zi += 1) { if (0) break\n/[/*]/; " + m + " if (0) break\n/[*/]/; }",
                        "for (let zi = 0; zi < 1; zi += 1) { if (0) continue\n/[/*]/; " + m
                        + " if (0) continue\n/[*/]/; }"):
            self.assert_hold(snippet)

    def test_d4_division_rule_and_controls(self):
        for code in ("a / b", "(a + b) / (c + d)", "arr[0] / arr[1]", "r /= n", "if (x) (y) / 2",
                     "if (a) { b = (c) / d; }", "proof / offset", "x.iff(1) / 2"):
            self.assertIsNotNone(pe.js_code_view(code), msg=code)
        for code in ("if (1) /a/", "if\n(1) /a/", "if (f(1)) /a/", "while (0) /a/", "for (;0;) /a/", "with (o) /a/",
                     "switch (x) /a/", "catch (e) /a/", "x\n/a/", "a /\nb", "break\n/a/", "await /a/", "yield /a/",
                     "of /a/", "a / of", "a / [1]", 'a / "b"', "a / = b", "a /== b", "(a))/b", "((a)/b", "a /",
                     "a / {"):
            self.assertIsNone(pe.js_code_view(code), msg=code)
        self.assertTrue({"of", "await", "yield", "break", "continue"} <= getattr(pe, "_JS_DIV_KEYWORDS", set()))
        self.assertTrue(pe._JS_KEYWORDS.isdisjoint({"of", "await", "yield"}))
        js = script()
        strip = pe._strip_comments(pe._JS_SENTINEL.join(js.replace("'", '"').split('"')[0::2]))
        self.assertEqual(strip.count("/"), 37)
        self.assertTrue(pe._division_only(strip))
        self.assertEqual(pe.scan_js(js), [])

    # D3-N-1: computed methods ](...) and computed class fields [...] = v
    def test_d3n1_computed_method_and_field(self):
        sinks = ('const zo = { ["inner" + "HTML"]() { return 1; } };',
                 'class ZC { ["inner" + "HTML"] = "<b>xss</b>"; }',
                 'class ZD { ["inner" + "HTML"]\n=\n"<b>xss</b>"; }',
                 'const zp = { ["a" + "b"] () { return 1; } };')
        for snippet in sinks:
            self.assertTrue(pe.js_string_index(snippet), msg=snippet)
            self.assertEqual(js_codes(js_insert(snippet)), ["JS_SINK"], msg=snippet)
        for code in ("lut[v] = 1;", "[a, b] = [b, a];", "let [p, q] = [1, 2];", 'x = ["a"] == y;', "a[0] = 1;"):
            self.assertFalse(pe.js_string_index(code), msg=code)
        code = pe.js_code_view(script())
        self.assertFalse(pe.js_string_index(code))
        self.assertNotIn(b"](", code.encode("ascii").translate(None, pe._WS_BYTES))

    def test_d4_floods_linear(self):
        self.assertTrue(callable(getattr(pe, "_paren_ok", None)))
        j = pe.CAPS["enhancer.js"]
        floods = ("if(1)/" * (j // 6), "(a)/b" * (j // 5 - 1) + "if(1)", "if(" * (j // 6) + ")/b" * (j // 6),
                  "(" * (j - 3) + "a/b", "if" + " " * (j - 8) + "(1)/b", "a / of" * (j // 6), "](" * (j // 2),
                  '[""]=' * (j // 5))
        for flood in floods:
            self.assertLessEqual(len(flood), j)
            self.assertLessEqual(gc_median_ms(lambda: pe.scan_js(flood)), 20.0, msg=flood[:12])
        self.assertLessEqual(gc_median_ms(lambda: pe._division_only("(a)/b" * (j // 5 - 1) + "if(1)")), 20.0)
        self.assertLessEqual(gc_median_ms(lambda: pe.js_string_index("[" * (j // 4) + '"' + "]=" * (j // 4))), 20.0)

    def test_matrix_and_bench_cover_delta4(self):
        names = set(s[0] for s in pe.scenarios())
        for n in ("d4_js_if_regex_sandwich", "d4_js_await_regex", "d4_js_break_asi", "d4_js_computed_method",
                  "d4_js_class_field"):
            self.assertIn(n, names)
        probes = set(p[0] for p in pe._probes())
        for n in ("d4_js_if_paren_flood", "d4_js_header_stack_flood", "d4_js_open_paren_flood",
                  "d4_js_call_bracket_flood", "d4_js_bracket_assign_flood", "d4_js_nested_assign_direct"):
            self.assertIn(n, probes)


class Delta5Tests(unittest.TestCase):
    """Item 786 D4 blind re-review D4-I-1, D4-I-2 and D4-N-1: every method fails on the parent dcfc05cc055c."""

    MID = 'ui.note[/inner/.source + /HTML/.source] = xss;'
    PRE = 'const xss = "<b>xss</b>"; '
    RCE = 'const zr = [].filter[/con/.source + /structor/.source](/return 42/.source)();'

    def assert_hold(self, snippet):
        js = js_insert(self.PRE + snippet)
        self.assertIsNone(pe.js_code_view(js), msg=snippet)
        files, trees = base_tree()
        files[pe.APP + "/enhancer.js"] = js.encode("ascii")
        pe._reseal(files)
        findings = pe.verify_files(files, trees)
        self.assertIn("JS_PUNCT", pe.codes(findings), msg=snippet)
        self.assertEqual(pe.report(findings, files, trees, None)["status"], "PHOTO_ENHANCER_HOLD", msg=snippet)

    def assert_scan_refused(self, snippet):
        js = js_insert(self.PRE + snippet)
        self.assertIsNone(pe.js_code_view(js), msg=repr(snippet))
        self.assertIn("JS_PUNCT", [f["code"] for f in pe.scan_js(js)], msg=repr(snippet))

    # D4-I-1: for await (...) puts await, not for, right before the header '('
    def test_d4i1_for_await_header_regex_refused(self):
        m = self.MID
        for snippet in ("async function zf() { if (0) for await (const zx of []) /a[/*]/; " + m + " /a[*/]/g; } zf();",
                        "async function zf() { if (0) for await (const zx of []) /a[/*]/; " + self.RCE
                        + " /a[*/]/g; return zr; } zf();",
                        "async function zf() { if (0) for await (const zx of []) /=a[/*]/; " + m
                        + " /=a[*/]/g; } zf();",
                        'async function zf() { if (0) for await (const x of []) /a"a/g; let s = "b";'
                        ' if (0) for await (const y of []) /a"a/g; }'):
            self.assert_hold(snippet)
        self.assertIn("await", pe._PAREN_HEADER_KEYWORDS)

    # D4-I-2: a block comment holding a line terminator is a line terminator for ASI
    def test_d4i2_multiline_comment_asi_refused(self):
        m = self.MID
        loop = "lbl: for (let zi = 0; zi < 1; zi += 1) { if (0) "
        for snippet in (loop + "break lbl /*\n*/ /a[/*]/; " + m + " /a[*/]/g; }",
                        loop + "continue lbl /*\n*/ /a[/*]/; " + self.RCE + " /a[*/]/g; }",
                        loop + 'break lbl /*\n*/ /a"a/g; let zs = "b"; /a"a/g; }'):
            self.assert_hold(snippet)
        for lt in ("\r", "\u2028", "\u2029"):
            self.assert_scan_refused(loop + "break lbl /*" + lt + "*/ /a[/*]/; " + m + " /a[*/]/g; }")
            self.assertEqual(pe._strip_comments("a /*" + lt + "*/ b"), "a \n b")
            self.assertEqual(pe._strip_comments("a // c" + lt + "b"), "a  " + lt + "b")
            self.assertIsNone(pe.js_code_view("x = 1; // c" + lt + "ui.note = /a/;"))
        self.assertEqual(pe._strip_comments("a /* c */ b"), "a   b")
        self.assertEqual(pe._strip_comments("a // c\nb"), "a  \nb")
        self.assertEqual(pe.scan_js(script()), [])

    # D4-N-1: vertical tab is whitespace for the paren and bracket passes of a direct scan_js call
    def test_d4n1_vertical_tab_direct_scan(self):
        self.assertEqual(pe.scan_js(js_insert('const a = ["x"];')), [])
        self.assertFalse(pe.js_string_index('const a = ["x"];'))
        self.assert_scan_refused("if\x0b(1) /a[/*]/; " + self.MID + " /a[*/]/g;")
        self.assertTrue(pe.js_string_index('a\x0b["k"]'))
        self.assertIsNone(pe.js_code_view("a\x0b/ b"))
        self.assertEqual(pe._HWS_B, b" \t")

    def test_d5_floods_linear(self):
        j = pe.CAPS["enhancer.js"]
        floods = ("for await (x) /b" * (j // 16), "for await (x of y) z / b;" * (j // 25), "/*\n*/" * (j // 6),
                  "/*\u2028*/ a / b" * (j // 13), "/*" + "x" * (j - 5) + "\u2029*/", "a\x0b[0]" * (j // 5),
                  "//\n" * (j // 3), "// a\u2028" * (j // 5))
        for flood in floods:
            self.assertLessEqual(len(flood), j)
            self.assertLessEqual(gc_median_ms(lambda: pe.scan_js(flood)), 20.0, msg=repr(flood[:12]))
        probes = set(p[0] for p in pe._probes())
        for n in ("d5_js_for_await_flood", "d5_js_for_await_direct", "d5_js_multiline_comment_flood",
                  "d5_js_ls_comment_flood", "d5_js_long_comment_tail_lt", "d5_js_vt_index_flood"):
            self.assertIn(n, probes)


def strip_oracle(text):
    """Slow reference for pe._strip_comments: one character at a time."""
    out, i, n = [], 0, len(text)
    terms = "\n\r\u2028\u2029"
    while i < n:
        two = text[i:i + 2]
        if two == "/*":
            end = text.find("*/", i + 2)
            if end < 0:
                return None
            out.append("\n" if any(c in terms for c in text[i + 2:end]) else " ")
            i = end + 2
        elif two == "//":
            out.append(" ")
            i += 2
            while i < n and text[i] not in terms:
                i += 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


class Delta6Tests(unittest.TestCase):
    """Item 786 D5 blind re-review D5-I-1, D5-N-1 and D5-N-2: every method fails on the parent 6058ee532aea."""

    MID = Delta5Tests.MID
    PRE = Delta5Tests.PRE
    RCE = Delta5Tests.RCE

    def assert_hold(self, snippet):
        js = js_insert(self.PRE + snippet)
        self.assertIsNone(pe.js_code_view(js), msg=snippet)
        files, trees = base_tree()
        files[pe.APP + "/enhancer.js"] = js.encode("ascii")
        pe._reseal(files)
        findings = pe.verify_files(files, trees)
        self.assertIn("JS_PUNCT", pe.codes(findings), msg=snippet)
        self.assertEqual(pe.report(findings, files, trees, None)["status"], "PHOTO_ENHANCER_HOLD", msg=snippet)

    # D5-I-1: Annex B.1.3 HTML-like comments '<!--' and '-->' are line comments in a classic script
    def test_d5i1_html_like_comments_refused(self):
        m, r = self.MID, self.RCE
        for snippet in ("<!-- /*\n" + m + "\n<!-- */",
                        "<!-- /*\n" + r + "\n<!-- */",
                        "--> /*\n" + m + "\n--> */",
                        "--> /*\n" + r + "\n--> */",
                        "/* m\n*/ --> /*\n" + m + "\n--> */"):
            self.assert_hold(snippet)
        self.assertIn("<!--", pe.JS_FORBIDDEN)
        self.assertIn("-->", pe.JS_FORBIDDEN)
        self.assertIsNone(pe.js_code_view("a = 1; <!-- b"))
        self.assertIsNone(pe.js_code_view("a = 1;\n--> b"))
        self.assertEqual(pe.scan_js(script()), [])

    def test_d5i1_hashbang_refused(self):
        self.assertIsNone(pe.js_code_view("#! x\nconst a = 1;"))
        self.assertIsNone(pe.js_code_view("#! /*\nconst zr = 1;\n*/"))
        self.assertIn("JS_PUNCT", [f["code"] for f in pe.scan_js("#! /*\n" + script())])

    # D5-N-1: non-ASCII JS whitespace in a direct scan_js / js_code_view / js_string_index call
    def test_d5n1_non_ascii_whitespace_direct_calls(self):
        for ws in ("\xa0", "\ufeff", "\u2000", "\u200a", "\u202f", "\u205f", "\u3000"):
            js = js_insert(self.PRE + "if" + ws + "(1) /a[/*]/; " + self.MID + " /a[*/]/g;")
            self.assertIsNone(pe.js_code_view(js), msg=repr(ws))
            self.assertIn("JS_PUNCT", [f["code"] for f in pe.scan_js(js)], msg=repr(ws))
        for code in ("if\xa0(1)", "if\ufeff(1)", 'a\xa0["k"]', '{ ["k"]\xa0: 1 }', '{ ["k"]\xa0() {} }',
                     'class ZC { ["k"]\xa0= 1; }'):
            self.assertTrue(pe.js_string_index(code), msg=repr(code))
        self.assertFalse(pe.js_string_index('const a = ["x"];'))
        self.assertEqual(pe._strip_comments("a /*\u2028*/ b"), "a \n b")

    # D5-N-2: every JS probe reaches 64 KiB; the tight 3-char '//<U+2028>' flood stays fast; parity vs oracle
    def test_d5n2_probe_sizes_and_strip_comments_speed(self):
        j = pe.CAPS["enhancer.js"]
        self.assertEqual(j, 65536)
        js_runs = (pe.scan_js, pe._division_only, pe.js_string_index, pe._strip_comments)
        names = set()
        for name, build, run in pe._probes():
            names.add(name)
            if run in js_runs:
                data = build()
                self.assertGreaterEqual(len(data), 65536, msg=name)
                if run is pe.scan_js:
                    self.assertLessEqual(len(data), j, msg=name)
        for n in ("d6_js_line_comment_ls_tight", "d6_js_html_comment_flood", "d6_js_nbsp_flood"):
            self.assertIn(n, names)
        for flood in ("//\u2028" * (j // 3 + 1), "//\r" * (j // 3 + 1), "/*\u2029*/" * (j // 5 + 1),
                      "/*\u2028*/ a / b" * (j // 11 + 1)):
            self.assertGreaterEqual(len(flood), 65536)
            self.assertLessEqual(gc_median_ms(lambda: pe._strip_comments(flood)), 20.0, msg=repr(flood[:6]))
        alphabet = ("/*", "*/", "//", "/", "*", "\n", "\r", "\u2028", "\u2029", "a", " ")
        cases = ["", "/", "//", "/*", "*/", "/**/", "/*/", "//\r\n", "a//b\u2028c", "/*\r*/x//y\u2029z"]
        seed = 786
        for _ in range(3000):
            parts = []
            for _k in range(seed % 13):
                seed = (seed * 1103515245 + 12345) % 2147483648
                parts.append(alphabet[seed % len(alphabet)])
            seed = (seed * 1103515245 + 12345) % 2147483648
            cases.append("".join(parts))
        for text in cases:
            self.assertEqual(pe._strip_comments(text), strip_oracle(text), msg=repr(text))


if __name__ == "__main__":
    unittest.main()
