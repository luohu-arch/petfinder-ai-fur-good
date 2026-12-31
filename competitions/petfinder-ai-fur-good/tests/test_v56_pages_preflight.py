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
    rels.update(rel for _, rel in P.EARLIER_LINKS + P.V58_LINKS + P.V59_LINKS + P.V60_LINKS)  # PR1
    return sorted(rels)


def real_text(rel):
    with open(os.path.join(COMP, rel), "rb") as f:
        return f.read().decode("ascii")


HTML = real_text(P.PORTAL + "/index.html")
CSS = real_text(P.PORTAL + "/app.css")
GOOD_HONESTY = ("MP4_HOLD_PENDING_KOKORO NEEDS_NATIVE_REVIEW v5.2.2 <code>8e29b8774057</code> 172.5 s Kokoro-82M "
                "docs/v521_launch_card.md <code>bf84f90a4bc8</code>")
CARD = "v5.2.2 8e29b8774057 172.5 s Kokoro-82M"


class StrSub(str):
    pass


class IntSub(int):
    pass


def html_codes(old, new):
    if old not in HTML:
        raise AssertionError("anchor missing: " + old[:40])
    return P.codes(P.scan_html(HTML.replace(old, new, 1)))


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
        self.assertEqual(rep["frozen_pins"], 20)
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
        self.assertEqual(P.scan_html(HTML), [])
        main = '<main class="layout">'
        self.assertIn("HTML_HANDLER", html_codes(main, main + '<p onmouseover="x"></p>'))
        self.assertIn("HTML_TAG", html_codes(main, main + "<svg>"))
        self.assertIn("HTML_SYNTAX", html_codes(main, main + "<p class='x'></p>"))
        self.assertIn("HTML_SYNTAX", html_codes(main, main + "<p <a>"))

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


class Delta1Tests(TreeCase):
    """One test per Item 768 R0 finding (I-1..I-5, N-1..N-3); every test fails on the parent commit."""

    # I-1: an unlistable parent must fail closed instead of skipping the exact-case check.
    def test_i1_unlistable_parent_hides_wrong_case(self):
        docs = self.p("docs")
        os.rename(self.p(P.OWN[0]), os.path.join(docs, P.OWN[0].split("/")[1].upper()))
        os.chmod(docs, 0o111)
        try:
            got = self.codes()
        finally:
            os.chmod(docs, 0o755)
        self.assertIn("FILE_UNSAFE", got)

    def test_i1_unlistable_root_parent_refused(self):
        os.chmod(self.tmp, 0o111)
        try:
            with self.assertRaises(P.Refusal):
                P.verify_tree(os.path.join(self.tmp, "COMP"))
        finally:
            os.chmod(self.tmp, 0o755)

    # I-2: HTML structure and CSS gaps.
    def test_i2_link_and_a_roles_bound(self):
        sheet = '<link rel="stylesheet" href="app.css">'
        self.assertIn("HTML_HREF", html_codes(sheet, '<link rel="stylesheet" href="../v56/index.html">'))
        self.assertIn("HTML_HREF", html_codes('<a href="../v56/index.html">', '<a href="app.css">'))
        self.assertIn("HTML_LINKS", html_codes(sheet, '<link href="app.css">'))

    def test_i2_duplicate_attribute(self):
        self.assertIn("HTML_SYNTAX", html_codes('<section class="panel" aria-labelledby="start-h">',
                                                '<section class="panel" class="panel" aria-labelledby="start-h">'))

    def test_i2_meta_whitelist_and_csp_position(self):
        self.assertIn("HTML_META", html_codes('content="no-referrer"', 'content="unsafe-url"'))
        moved = HTML.replace(P.CSP_LINE + "\n", "", 1).replace("<body>\n", "<body>\n" + P.CSP_LINE + "\n", 1)
        self.assertIn("CSP", P.codes(P.scan_html(moved)))

    def test_i2_unclosed_tag(self):
        self.assertIn("HTML_SYNTAX", html_codes("</main>\n", ""))

    def test_i2_css_gaps(self):
        base = "body { margin: 0; }"
        self.assertIn("CSS", P.codes(P.scan_css(CSS.replace(base, 'body { margin: 0; content : "x"; }'))))
        self.assertIn("CSS", P.codes(P.scan_css(CSS.replace(base, 'body { background: image-set("x.png" 1x); }'))))
        self.assertIn("CSS", P.codes(P.scan_css("{ \xe9")))

    # I-3: hash, phone, obfuscation and entity bypasses.
    def test_i3_code_hash_variants(self):
        for v in ("<CODE>0123456789ab</CODE>", '<code class="x">0123456789ab</code>', "<code> 0123456789ab </code>",
                  "<code>0123456789AB</code>"):
            self.assertEqual(P.codes(P.honesty(GOOD_HONESTY + " " + v, CARD)), ["HONESTY"], v)

    def test_i3_phone_formats(self):
        for t in ("call (555) 12" "3-4567", "+1 (555) 12" "3-4567", "+60 (12) 34" "5 6789", "012/34" "5/6789",
                  "012 345\n67" "89"):
            self.assertTrue(P.phone_like(t), t)

    def test_i3_wrapped_and_split_phrases(self):
        for t in ("the video\nis ready", "native  reviewed", "mp4-ready"):
            self.assertIn("HONESTY", P.codes(P.scan_common("index.html", t, True)), t)
        for t in ("donate\nnow", "Pay-Pal", "Pay<code>Pal</code>"):
            self.assertIn("PAYMENT", P.codes(P.scan_common("index.html", t, True)), t)

    def test_i3_obfuscated_handle(self):
        h = P.COMMERCIAL_HANDLES[0]
        for t in (h[:2] + "*" + h[2:], h[:2] + "<code>" + h[2:] + "</code>"):
            self.assertIn("IDENTITY_LEAK", P.codes(P.scan_common("x", t, False)), t)

    def test_i3_named_at_entity(self):
        self.assertEqual(P.codes(P.scan_common(P.OWN[0], "x &" "commat; y", False)), ["PII"])

    # I-4: bounded honesty and id_hits.
    def test_i4_honesty_capped_and_linear(self):
        self.assertEqual(P.codes(P.honesty("<code>abcdef012345</code>" * 10486, "")), ["FILE_OVERSIZE"])
        self.assertIn("launch card over the size cap", str(P.honesty(GOOD_HONESTY, "a" * (P.FROZEN_CAP + 1))))

    def test_i4_id_hits_flood_stops(self):
        ids = P.build_ids(["p" * 32], ["p" * 9])
        self.assertEqual(P.id_hits("p" * P.OWN_CAP, ids), P.MAX_ID_CANDIDATES + 1)
        self.assertEqual(P.id_hits("a" * P.OWN_CAP, P.build_ids(["a"], ["ab"])), P.MAX_ID_CANDIDATES + 1)
        with self.assertRaises(P.Refusal):
            P.id_hits("p" * (P.OWN_CAP + 1), ids)

    def test_i4_bench_has_f27_f28(self):
        names = [n for n, _, _ in P._probes()]
        self.assertIn("f27_honesty_16k_codes_vs_256k_a_card", names)
        self.assertIn("f28_id_hits_128k_overlap_9char_all_hit", names)

    # I-5: fail-closed public API.
    def test_i5_ids_ok_never_raises(self):
        self.assertFalse(P.ids_ok({1: 2, "n": 0, "pf": (0, frozenset())}))
        self.assertFalse(P.ids_ok({"by_len": {3: {"abc"}}, "pf": (3, frozenset({"zzz"})), "n": 1}))
        self.assertFalse(P.ids_ok({"by_len": {3: {123}}, "pf": (3, frozenset({123})), "n": 1}))
        self.assertFalse(P.ids_ok({"by_len": {3: set()}, "pf": (3, frozenset({"abc"})), "n": 1}))
        with self.assertRaises(P.Refusal):
            P.id_hits("abc", {"by_len": {3: {"abc"}}, "pf": (3, frozenset({"zzz"})), "n": 1})

    def test_i5_simulate_matrix_no_silent_default(self):
        for bad in ("", False):
            with self.assertRaises(P.Refusal):
                P.simulate_matrix(bad)

    def test_i5_load_train_ids_counts(self):
        csvp = os.path.join(self.tmp, "train.csv")
        with open(csvp, "w") as f:
            f.write("Type,RescuerID,PetID\n1,%s,%s\n" % (P.SYN_IDS[1], P.SYN_IDS[0]))
        for bad in ((IntSub(1), IntSub(1)), (True, True), None, [1, 1]):
            with self.assertRaises(P.Refusal):
                P.load_train_ids(csvp, bad)

    def test_i5_direct_api_types(self):
        calls = (lambda: P.scan_html(None), lambda: P.scan_html(StrSub(HTML)), lambda: P.scan_css(None),
                 lambda: P.scan_css(StrSub(CSS)), lambda: P.phone_like(None), lambda: P.hygiene("x", "str"),
                 lambda: P.manifest_obj(None), lambda: P.honesty(None, None), lambda: P.redos_bench("25"),
                 lambda: P.redos_bench(True), lambda: P.scan_common("x", None, True))
        for i, call in enumerate(calls):
            with self.assertRaises(P.Refusal, msg=str(i)):
                call()

    # N-1: bare domains.
    def test_n1_bare_domains(self):
        for t in ("example.com", "vimeo.com", "t.me/shelter", "wa.me/12"):
            self.assertIn("URL", html_codes("Privacy</h2>", "Privacy " + t + "</h2>"), t)

    # N-2: each GC mode uses the median of 3 runs.
    def test_n2_median_of_three(self):
        calls = []
        old_probes, old_time = P._probes, P._time
        P._probes = lambda: [("one", lambda: "x", len)]
        P._time = lambda fn: calls.append(1) or 1.0
        try:
            rep, rc = P.redos_bench()
        finally:
            P._probes, P._time = old_probes, old_time
        self.assertEqual((rc, len(calls)), (0, 6))

    # N-3: bounded train.csv read and link targets from the parsed hrefs.
    def test_n3_train_csv_bounded_read(self):
        csvp = os.path.join(self.tmp, "train.csv")
        with open(csvp, "w") as f:
            f.write("Type,RescuerID,PetID\n1,%s,%s\n" % (P.SYN_IDS[1], P.SYN_IDS[0]))
        caps = []
        old = P.CappedReader

        class Spy(old):
            def __init__(self, fd, cap):
                caps.append(cap)
                super().__init__(fd, cap)

        P.CappedReader = Spy
        try:
            P.load_train_ids(csvp, (1, 1))
        finally:
            P.CappedReader = old
        self.assertEqual(caps, [P.CSV_CAP])
        fd = os.open(csvp, os.O_RDONLY)
        try:
            with self.assertRaises(P.Refusal):
                old(fd, 8).read()
        finally:
            os.close(fd)

    def test_n3_link_target_from_parsed_hrefs(self):
        files = P.read_tree(self.root)[1]
        html = HTML.replace('<a href="../v56/index.html">Open', '<a href="../v56_share_studio/index.html">Open'
                            ' ../v56/index.html', 1)
        files[P.PORTAL + "/index.html"] = html.encode("ascii")
        files = P._reseal(files)
        del files["web/v56/index.html"]
        self.assertNotIn("LINK_TARGET", P.codes(P.verify_files(files)))


class Delta2Tests(TreeCase):
    """One or more tests per Item 768 Delta-1 finding (D1-I-1..D1-I-3, D1-N-1..D1-N-2); every test fails on the
    parent commit."""

    def files(self):
        return P.read_tree(self.root)[1]

    # D1-I-1: an unterminated '<' must not hide text from the tag-stripped view.
    def test_d1_i1_strip_tags_keeps_unterminated_text(self):
        self.assertEqual(P.strip_tags("a < b <c>d"), "a  b d")
        self.assertEqual(P.strip_tags("x <= 120 Pay<code>Pal</code>"), "x = 120 PayPal")
        self.assertEqual(P.strip_tags("no tags < here"), "no tags < here")

    def test_d1_i1_own_doc_tag_split_after_lt(self):
        files = self.files()
        h = P.COMMERCIAL_HANDLES[0]
        doc = files[P.OWN[0]].decode("ascii")
        end = doc.index("\n", doc.index("lines `<= 120` columns")) + 1
        for ins, want in ((h[:2] + "<code>" + h[2:] + "</code>", "IDENTITY_LEAK"),
                          ("01234" "<code>56789</code>", "PII"), ("&" "<code>commat;</code>", "PII")):
            f = dict(files)
            f[P.OWN[0]] = (doc[:end] + ins + "\n" + doc[end:]).encode("ascii")
            self.assertEqual(P.codes(P.verify_files(f)), [want], ins)

    def test_d1_i1_scan_common_unterminated_lt(self):
        h = P.COMMERCIAL_HANDLES[0]
        for t, web, want in (("a < b Pay<code>Pal</code>", True, "PAYMENT"),
                             ("a < b the video<code> is ready</code>", True, "HONESTY"),
                             ("a < b " + h[:2] + "<code>" + h[2:] + "</code>", False, "IDENTITY_LEAK"),
                             ("a < b 01234" "<code>56789</code>", False, "PII"),
                             ("a < b &" "<code>commat;</code>", False, "PII")):
            self.assertEqual(P.codes(P.scan_common("index.html" if web else "x", t, web)), [want], t)

    # D1-I-2: tag-split and 0x-prefixed hex runs on the portal.
    def test_d1_i2_honesty_split_and_prefixed_hashes(self):
        files = self.files()
        for new in ("Privacy <code>012345</code><code>6789ab</code></h2>", "Privacy 012345<code>6789ab</code></h2>",
                    "Privacy <code>0x0123456789ab</code></h2>", "Privacy <code>0X0123456789AB</code></h2>",
                    "Privacy 0x0x0123456789ab</h2>"):
            f = P._reseal(P._edit(files, P.PORTAL + "/index.html", "Privacy</h2>", new))
            self.assertEqual(P.codes(P.verify_files(f)), ["HONESTY"], new)

    def test_d1_i2_hex_tokens_prefix(self):
        self.assertEqual(P.hex_tokens("0X0123456789AB"), {"0123456789ab"})
        self.assertEqual(P.honesty(GOOD_HONESTY.replace("<code>8e29", "<code>0x8e29"), CARD), [])

    # D1-I-3: casefold / lower-case expansion is capped and the scanners stay linear.
    def test_d1_i3_id_hits_casefold_cap(self):
        ids = P.build_ids([P.SYN_IDS[1]], [P.SYN_IDS[0]])
        for t in ("\ufb03" * P.OWN_CAP, "\u00df" * (P.OWN_CAP // 2 + 1)):
            with self.assertRaises(P.Refusal):
                P.id_hits(t, ids)
        self.assertEqual(P.id_hits("\u00df" * (P.OWN_CAP // 2), ids), 0)

    def test_d1_i3_scan_common_cap(self):
        for t in ("a" * (P.OWN_CAP + 1), "\u0130" * P.OWN_CAP):
            with self.assertRaises(P.Refusal):
                P.scan_common("x", t, False)
        self.assertEqual(P.scan_common("index.html", "a " * (P.OWN_CAP // 2), True), [])

    def test_d1_i3_bench_has_new_probes(self):
        names = [n for n, _, _ in P._probes()]
        for n in ("id_hits_128k_casefold_3x", "scan_common_128k_ascii_1char_words", "scan_common_128k_non_ascii"):
            self.assertIn(n, names)

    # D1-N-1: head after body; CappedReader cap type.
    def test_d1_n1_head_after_body(self):
        head = HTML[HTML.index("<head>"):HTML.index("</head>\n") + 8]
        moved = HTML.replace(head, "", 1).replace("</body>\n", "</body>\n" + head, 1)
        self.assertIn("<head> after <body>", [f["detail"] for f in P.scan_html(moved)])

    def test_d1_n1_capped_reader_cap(self):
        fd = os.open(os.path.join(COMP, P.OWN[0]), os.O_RDONLY)
        try:
            for bad in (-1, None, True, IntSub(8), 1.0):
                with self.assertRaises(P.Refusal, msg=repr(bad)):
                    P.CappedReader(fd, bad)
            self.assertEqual(len(P.CappedReader(fd, 0).read(0)), 0)
        finally:
            os.close(fd)

    # D1-N-2: a parenthesised digit run glued to a word; </code boundary.
    def test_d1_n2_phone_glued_paren(self):
        for t in ("call(01234" "56789)", "tel(+60)(12)34" "5 6789"):
            self.assertTrue(P.phone_like(t), t)
        for t in ("call (555) 12" "3-4567", "+1 (555) 12" "3-4567", "+60 (12) 34" "5 6789"):
            self.assertTrue(P.phone_like(t), t)
        for t in ("f(1234) g(5678)", "8e29b8774057 (bf84f90a4bc8)", "1234((  ))5678"):
            self.assertFalse(P.phone_like(t), t)

    def test_d1_n2_code_values_close_boundary(self):
        self.assertEqual(P.code_values("<code>ab</codec>cd</code >x<code>e</code>"), ["ab</codec>cd", "e"])


def _enhancer_portal_pin():
    """FROZEN_TREES["web/v56_portal"] read from the layer-2 verifier source with ast (never imported or run)."""
    import ast
    with open(os.path.join(COMP, "scripts", "v56_photo_enhancer.py"), "rb") as f:
        tree = ast.parse(f.read().decode("ascii"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and [getattr(t, "id", None) for t in node.targets] == ["FROZEN_TREES"]:
            return ast.literal_eval(node.value)["web/v56_portal"]
    return None


class Item801DagTests(TreeCase):
    """Item 801 DAG layer 3: four published directories, three portal links, upward-only pins."""

    PE = "web/v56_photo_enhancer"

    def test_photo_enhancer_published_and_linked(self):
        self.assertEqual(P.LINKS[-1], "../v56_photo_enhancer/index.html")
        self.assertEqual(P.SITE_DIRS[self.PE], ("MANIFEST.json", "app.css", "enhancer.js", "index.html"))
        self.assertEqual(P.FROZEN_SIZES[self.PE + "/MANIFEST.json"], 649)
        self.assertEqual(P.SUB_STATUS[self.PE], {"video_status": "MP4_HOLD_PENDING_KOKORO",
                                                 "translation_status": "NEEDS_NATIVE_REVIEW"})
        rep = P.verify_tree(COMP)
        self.assertEqual(rep["status"], "PAGES_PREFLIGHT_GO", rep["findings"])
        self.assertEqual(rep["links"][-1], "../v56_photo_enhancer/index.html")
        self.assertIn(self.PE, rep["site_dirs"])
        self.assertEqual(HTML.count('<a href="../v56_photo_enhancer/index.html">'), 1)

    def test_layer_pins_are_upward_only(self):
        self.assertEqual(P.portal_tree_id(dict((n, real_text(P.PORTAL + "/" + n).encode("ascii"))
                                               for n in P.PORTAL_NAMES)), P.PORTAL_TREE)
        self.assertEqual(_enhancer_portal_pin(), P.PORTAL_TREE)
        self.assertIn("scripts/v56_photo_enhancer.py", P.FROZEN)
        self.assertNotIn("scripts/v56_pages_release_reconcile.py", P.FROZEN)
        rep = P.verify_tree(COMP)
        self.assertEqual((rep["portal_tree"], rep["portal_tree_matches_layer2_pin"]), (P.PORTAL_TREE, True))

    def test_portal_tree_drift_holds(self):
        rel = P.PORTAL + "/index.html"
        with open(self.p(rel), "rb") as f:
            data = f.read().replace(b"Start here", b"Begin here", 1)
        with open(self.p(rel), "wb") as f:
            f.write(data)
        files = dict((n, data if n == "index.html" else real_text(P.PORTAL + "/" + n).encode("ascii"))
                     for n in P.ASSETS)
        with open(self.p(P.PORTAL + "/" + P.MANIFEST), "wb") as f:
            f.write(P.manifest_bytes(files))
        self.assertEqual(self.codes(), ["PORTAL_TREE"])

    def test_enhancer_disk_edit_holds(self):
        with open(self.p(self.PE + "/app.css"), "ab") as f:
            f.write(b"\n")
        self.assertEqual(self.codes(), ["FROZEN_DRIFT", "SITE_MANIFEST"])


# git tree id of web/v56_portal when index.html carries mode 100755 (git and layer 2 agree; Item 989 PR1).
EXEC_TREE_PREFIX = "9ebd0fbef676"  # PR1 (Item 989)


class Item801Delta1Tests(TreeCase):
    """Item 801 Delta-1: R0 I-1 (portal tree modes and extra entries) and I-2 (exact-type portal helpers)."""

    def portal(self):
        return dict((n, real_text(P.PORTAL + "/" + n).encode("ascii")) for n in P.PORTAL_NAMES)

    def test_i1_executable_index_holds_portal_tree(self):
        os.chmod(self.p(P.PORTAL + "/index.html"), 0o755)
        rep = P.verify_tree(self.root)
        self.assertEqual(rep["codes"], ["PORTAL_TREE"])
        self.assertEqual(rep["status"], "PAGES_PREFLIGHT_HOLD")
        self.assertTrue(rep["portal_tree"].startswith(EXEC_TREE_PREFIX), rep["portal_tree"])
        self.assertIs(rep["portal_tree_matches_layer2_pin"], False)

    def test_i1_read_tree_records_portal_modes(self):
        os.chmod(self.p(P.PORTAL + "/app.css"), 0o744)
        modes = {}
        fs, files = P.read_tree(self.root, modes)
        self.assertEqual(fs, [])
        self.assertEqual(modes, {"MANIFEST.json": False, "app.css": True, "index.html": False})
        self.assertEqual(P.codes(P.check_portal_tree(files, modes)), ["PORTAL_TREE"])
        self.assertEqual(P.check_portal_tree(files, dict.fromkeys(P.PORTAL_NAMES, False)), [])

    def test_i1_extra_file_clears_portal_tree(self):
        with open(self.p(P.PORTAL + "/extra.txt"), "wb") as f:
            f.write(b"x\n")
        rep = P.verify_tree(self.root)
        self.assertEqual(rep["codes"], ["SITE_LISTING"])
        self.assertIsNone(rep["portal_tree"])
        self.assertIs(rep["portal_tree_matches_layer2_pin"], False)

    def test_i1_extra_subdir_clears_portal_tree(self):
        os.mkdir(self.p(P.PORTAL + "/sub"))
        rep = P.verify_tree(self.root)
        self.assertEqual(rep["codes"], ["SITE_LISTING"])
        self.assertIsNone(rep["portal_tree"])
        self.assertIs(rep["portal_tree_matches_layer2_pin"], False)

    def test_i2_portal_tree_id_exact_types(self):
        good = self.portal()
        self.assertEqual(P.portal_tree_id(good, None), P.PORTAL_TREE)
        self.assertEqual(P.portal_tree_id(good, dict.fromkeys(P.PORTAL_NAMES, False)), P.PORTAL_TREE)
        self.assertTrue(P.portal_tree_id(good, {"index.html": True}).startswith(EXEC_TREE_PREFIX))
        bad_portals = ({1: b"a", "app.css": b"b", "index.html": b"c"}, None, [], "x", list(good.items()),
                       dict(good, **{"index.html": "text"}), dict((StrSub(k), v) for k, v in good.items()),
                       dict(good, extra=b""), {"app.css": b"", "index.html": b""})
        for portal in bad_portals:
            self.assertIsNone(P.portal_tree_id(portal))
        for modes in ([], {1: True}, {"index.html": 1}, {"index.html": IntSub(1)}, {"x.css": True},
                      {StrSub("index.html"): True}, "index.html"):
            self.assertIsNone(P.portal_tree_id(good, modes))

    def test_i2_check_portal_tree_refuses_bad_input(self):
        files = dict((P.PORTAL + "/" + n, b) for n, b in self.portal().items())
        self.assertEqual(P.check_portal_tree(files), [])
        for bad in (None, [], (), "web/v56_portal/index.html", list(files.items())):
            with self.assertRaises(P.Refusal):
                P.check_portal_tree(bad)
        for modes in ([], {1: True}, {"index.html": 1}, {"x.css": False}, "index.html"):
            with self.assertRaises(P.Refusal):
                P.check_portal_tree(files, modes)
        self.assertEqual(P.check_portal_tree({1: b"a", "x": b"b"}), [])


class V57Dem4Tests(TreeCase):
    """v5.7 C-DEM-4: the portal links the 4 earlier routes (existence-only targets, 0 new content pins)."""

    def test_earlier_hrefs_constant(self):
        self.assertEqual(P.EARLIER_HREFS, ("../", "../v5/", "../v51/", "../v52/"))
        self.assertEqual(P.LINKS, ("../v56/index.html", "../v56_share_studio/index.html",
                                   "../v56_photo_enhancer/index.html"))

    def test_real_tree_go_with_new_portal_tree(self):
        rep = P.verify_tree(COMP)
        self.assertEqual((rep["status"], rep["findings"]), ("PAGES_PREFLIGHT_GO", []))
        self.assertEqual(rep["portal_tree"], P.PORTAL_TREE)
        self.assertEqual(rep["earlier_links"], list(P.EARLIER_HREFS))

    def test_each_earlier_href_exactly_once(self):
        for href in P.EARLIER_HREFS:
            self.assertEqual(HTML.count('<a href="%s">' % href), 1, href)
            self.assertEqual(html_codes('<a href="%s">' % href, '<a href="../v56/index.html">'), ["HTML_LINKS"])
        dup = HTML.replace("</ol>\n</section>\n<section", '</ol>\n<a href="../v5/">x</a>\n</section>\n<section', 1)
        self.assertIn("HTML_LINKS", P.codes(P.scan_html(dup)))

    def test_root_absolute_external_and_missing_target(self):
        self.assertEqual(html_codes('<a href="../v52/">', '<a href="/v52/">'), ["HTML_HREF", "HTML_LINKS"])
        self.assertIn("HTML_HREF", html_codes('<a href="../v52/">', '<a href="https://example.org/v52/">'))
        os.remove(self.p("web/v52/index.html"))
        self.assertEqual(self.codes(), ["FILE_UNSAFE", "LINK_TARGET"])

    def test_csp_media_and_honesty_kept(self):
        self.assertEqual(HTML.count(P.CSP_LINE), 1)
        for tag in ("<video", "<iframe", "<audio", "<embed", "<object"):
            self.assertNotIn(tag, HTML.lower())
        for token in P.URL_TOKENS:
            self.assertNotIn(token, HTML.replace(P.CSP_LINE, "", 1).lower())
        for fact in P.DEMO_FACTS + ("MP4_HOLD_PENDING_KOKORO", "NEEDS_NATIVE_REVIEW"):
            self.assertIn(fact, HTML)


class V58RepinTests(TreeCase):
    """Item 863 (re-pinned by Item 890): portal links ../v58_shelter_posters/index.html (existence-only target)."""

    V58 = "../v58_shelter_posters/index.html"

    def test_v58_hrefs_constant_and_tree_pin(self):
        self.assertEqual(P.V58_LINKS, ((self.V58, "web/v58_shelter_posters/index.html"),))
        self.assertEqual(P.V58_HREFS, (self.V58,))
        self.assertEqual(
            P.HREFS,
            ("app.css",) + P.LINKS + P.EARLIER_HREFS + P.V58_HREFS + P.V59_HREFS + P.V60_HREFS,  # PR1
        )
        self.assertEqual(P.PORTAL_TREE, "2d8837965257aeb2233d900598876a2e9cfa0848")  # PR1 (Item 989)
        self.assertEqual(P.FROZEN["scripts/v56_photo_enhancer.py"][:12], "565023dc66fc")  # PR1 (Item 989)

    def test_real_tree_go_reports_v58_link(self):
        rep = P.verify_tree(COMP)
        self.assertEqual((rep["status"], rep["findings"]), ("PAGES_PREFLIGHT_GO", []))
        self.assertEqual(rep["v58_links"], [self.V58])
        self.assertEqual(rep["portal_files"]["index.html"]["bytes"], 5050)  # PR1 (Item 989)
        self.assertEqual(rep["portal_files"]["index.html"]["sha256"][:12], "3b9d7869b1b0")  # PR1 (Item 989)

    def test_v58_href_exactly_once(self):
        anchor = '<a href="%s">' % self.V58
        self.assertEqual(HTML.count(anchor), 1)
        self.assertEqual(html_codes(anchor, '<a href="../v56/index.html">'), ["HTML_LINKS"])
        dup = HTML.replace("</ol>\n</section>\n<section", '</ol>\n%sx</a>\n</section>\n<section' % anchor, 1)
        self.assertNotEqual(dup, HTML)
        self.assertIn("HTML_LINKS", P.codes(P.scan_html(dup)))

    def test_v58_root_absolute_external_and_missing_target(self):
        anchor = '<a href="%s">' % self.V58
        self.assertEqual(html_codes(anchor, '<a href="/v58_shelter_posters/index.html">'), ["HTML_HREF", "HTML_LINKS"])
        self.assertIn("HTML_HREF", html_codes(anchor, '<a href="https://example.org/v58_shelter_posters/">'))
        self.assertIn("HTML_HREF", html_codes(anchor, '<a href="../v58_shelter_posters/Index.html">'))
        os.remove(self.p("web/v58_shelter_posters/index.html"))
        self.assertEqual(self.codes(), ["FILE_UNSAFE", "LINK_TARGET"])

    def test_matrix_has_v58_rows(self):
        rep, rc = P.simulate_matrix(COMP)
        self.assertEqual((rc, rep["status"], rep["scenarios"], rep["failed"]), (0, "MATRIX_GO", 97, 0))  # PR1
        names = [r["scenario"] for r in rep["rows"]]
        for name in ("v58_link_dropped", "v58_link_root_absolute", "v58_target_missing", "native_label_removed"):
            self.assertEqual(names.count(name), 1, name)


class V59RepinTests(TreeCase):
    """Item 890: portal links ../v59_mondrian_triage/index.html (existence-only target, tree re-pin)."""

    V59 = "../v59_mondrian_triage/index.html"

    def test_v59_hrefs_constant_and_tree_pin(self):
        self.assertEqual(P.V59_LINKS, ((self.V59, "web/v59_mondrian_triage/index.html"),))
        self.assertEqual(P.V59_HREFS, (self.V59,))
        self.assertEqual(
            P.HREFS,
            ("app.css",) + P.LINKS + P.EARLIER_HREFS + P.V58_HREFS + P.V59_HREFS + P.V60_HREFS,  # PR1
        )
        self.assertEqual(P.PORTAL_TREE, "2d8837965257aeb2233d900598876a2e9cfa0848")  # PR1 (Item 989)
        self.assertEqual(P.FROZEN["scripts/v56_photo_enhancer.py"][:12], "565023dc66fc")  # PR1 (Item 989)

    def test_real_tree_go_reports_v59_link(self):
        rep = P.verify_tree(COMP)
        self.assertEqual((rep["status"], rep["findings"]), ("PAGES_PREFLIGHT_GO", []))
        self.assertEqual(rep["v59_links"], [self.V59])
        self.assertEqual(rep["portal_files"]["index.html"]["bytes"], 5050)  # PR1 (Item 989)
        self.assertEqual(rep["portal_files"]["index.html"]["sha256"][:12], "3b9d7869b1b0")  # PR1 (Item 989)

    def test_v59_href_exactly_once(self):
        anchor = '<a href="%s">' % self.V59
        self.assertEqual(HTML.count(anchor), 1)
        self.assertEqual(html_codes(anchor, '<a href="../v56/index.html">'), ["HTML_LINKS"])
        dup = HTML.replace("</ol>\n</section>\n<section", '</ol>\n%sx</a>\n</section>\n<section' % anchor, 1)
        self.assertNotEqual(dup, HTML)
        self.assertIn("HTML_LINKS", P.codes(P.scan_html(dup)))

    def test_v59_root_absolute_external_and_missing_target(self):
        anchor = '<a href="%s">' % self.V59
        self.assertEqual(html_codes(anchor, '<a href="/v59_mondrian_triage/index.html">'), ["HTML_HREF", "HTML_LINKS"])
        self.assertIn("HTML_HREF", html_codes(anchor, '<a href="https://example.org/v59_mondrian_triage/">'))
        self.assertIn("HTML_HREF", html_codes(anchor, '<a href="../v59_mondrian_triage/Index.html">'))
        os.remove(self.p("web/v59_mondrian_triage/index.html"))
        self.assertEqual(self.codes(), ["FILE_UNSAFE", "LINK_TARGET"])

    def test_matrix_has_v59_rows(self):
        rep, rc = P.simulate_matrix(COMP)
        self.assertEqual((rc, rep["status"], rep["scenarios"], rep["failed"]), (0, "MATRIX_GO", 97, 0))  # PR1
        names = [r["scenario"] for r in rep["rows"]]
        for name in ("v59_link_dropped", "v59_link_root_absolute", "v59_target_missing"):
            self.assertEqual(names.count(name), 1, name)


if __name__ == "__main__":
    unittest.main()
